"""Authority, scope and page identity are prepared before event/source row locks.

Decision #86 merges the two event-website write designs. This layer (events programme)
runs first, outside any domain transaction: it re-reads the actor, declares the write
scope (tenant keys, event credentials and tenant gates for every tenant/account the
event touches) and pre-allocates the EventPage primary key. Object bytes are then
reserved, journalled and written by ``event_asset_transaction`` (Pages), which replays
the locked domain operation and attaches each verified object in one commit.
"""
from django.utils.translation import gettext
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps

from django.db import connection
from rest_framework.exceptions import ValidationError

from apps.events import event_authority
from apps.events.event_permissions import VIEW, EDIT_DETAILS, PUBLISH_SCHEDULE
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from .models import Event, EventSeries
from .models_website import EventPage
from .website_copy import owner
from .website_visibility import effective_page
from .clone_preparation import page_identity
from apps.transaction_guards import in_domain_transaction

_prepared = ContextVar("prepared_website_write", default=None)


@dataclass
class PreparedWrite:
    page_source: tuple | None
    prepared_page_id: int | None


def current_page(target):
    return EventPage.objects.filter(series=target).first() if isinstance(target, EventSeries) else effective_page(target)


def _fresh_actor(actor):
    """Authority is decided on the current account row, never the request's cached
    instance: a deactivated or suspended actor must not reach upload bytes."""
    from .services_preflight import fresh_actor
    return fresh_actor(actor)


def _declared_scope(target, actor):
    """The same tenant/account/event declaration ``event_write`` locks, discovered early."""
    from .programme_locks import event_scopes
    if isinstance(target, EventSeries):
        event_ids = tuple(Event.objects.filter(series_id=target.pk).order_by("pk").values_list("pk", flat=True))
    else:
        event_ids = (target.pk,)
    tenants, accounts = {target.makerspace_id}, {actor.pk}
    for event_id in event_ids:
        ts, ac = event_scopes(event_id=event_id)
        tenants.update(ts)
        accounts.update(ac)
    return event_ids, tuple(sorted(tenants)), tuple(sorted(accounts))


def _prepare(target, actor):
    event_authority.require(actor, target, VIEW)
    if not (event_authority.can(actor, target, EDIT_DETAILS) or event_authority.can(actor, target, PUBLISH_SCHEDULE)):
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied()
    page = current_page(target)
    own = EventPage.objects.filter(**owner(target)).first()
    if own:
        page_id = own.pk
    else:
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval(pg_get_serial_sequence(%s, 'id'))", [EventPage._meta.db_table])
            page_id = cursor.fetchone()[0]
    return PreparedWrite(page_source=page_identity(page), prepared_page_id=page_id)


def prepared_page_write(callback):
    @wraps(callback)
    def wrapped(target, *, actor, **kwargs):
        if in_domain_transaction():
            raise RuntimeError("Prepare website assets before domain transactions.")
        actor = _fresh_actor(actor)
        # Authorize before either key context or the page-id sequence allocation.
        from .feature_gates import require_feature
        target = type(target).objects.select_related("makerspace").get(pk=target.pk)
        event_authority.require(actor, target, VIEW)
        require_feature(target, "events.website")
        if not (event_authority.can(actor, target, EDIT_DETAILS)
                or event_authority.can(actor, target, PUBLISH_SCHEDULE)):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied()
        if callback.__name__ == "upload_asset":
            event_authority.require(actor, target, EDIT_DETAILS)
        elif callback.__name__ == "save_content":
            require_content_authority(target, actor, kwargs["data"])
        from apps.events.services_capabilities import admit_capabilities
        def revalidate(fresh):
            live = _fresh_actor(actor)
            event_authority.require(live, fresh, VIEW)
            if not (event_authority.can(live, fresh, EDIT_DETAILS)
                    or event_authority.can(live, fresh, PUBLISH_SCHEDULE)):
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied()
            if callback.__name__ == "upload_asset":
                event_authority.require(live, fresh, EDIT_DETAILS)
            elif callback.__name__ == "save_content":
                require_content_authority(fresh, live, kwargs["data"])
        target = admit_capabilities(target, "website_preparation.wrapped", actor=actor, revalidate=revalidate)
        event_ids, tenants, _accounts = _declared_scope(target, actor)
        with ExitStack() as stack:
            from apps.encryption.preparation import prepare_tenants
            from .credentials.preparation import prepare_event_credentials
            stack.enter_context(prepare_tenants(tenants))
            stack.enter_context(prepare_event_credentials(event_ids))
            for tenant_id in tenants:
                stack.enter_context(boundary_tenant_write(tenant_id))
            token = _prepared.set(_prepare(target, actor))
            try:
                return callback(target, actor=actor, **kwargs)
            finally:
                _prepared.reset(token)
    from apps.encryption.events_admission import strict_entry
    return strict_entry(wrapped)


def require_content_authority(target, actor, data):
    """Compare the same public page fields as the locked Pages callback."""
    from copy import deepcopy
    from .serializers_website import WebsiteContentInput
    from .website_projection import project
    from .website_content import PAGE_FIELDS, SECTION_FIELDS, SECTION_DETAIL_DEFAULTS
    serializer = WebsiteContentInput(data=data)
    serializer.is_valid(raise_exception=True)
    normalized, before = deepcopy(serializer.validated_data), project(target)
    if "section_order" in data and "EDITORIAL" not in data["section_order"]:
        normalized["section_order"].remove("EDITORIAL")
        normalized["section_order"].insert(before["section_order"].index("EDITORIAL"), "EDITORIAL")
    if "section_enabled" in data and "EDITORIAL" not in data["section_enabled"]:
        normalized["section_enabled"]["EDITORIAL"] = before["section_enabled"].get("EDITORIAL", True)
    previous = {row["slug"]: row for row in before["sections"]}
    for row in normalized["sections"]:
        for key, default in SECTION_DETAIL_DEFAULTS.items():
            row.setdefault(key, previous.get(row["slug"], {}).get(key, default))
    fields = (*SECTION_FIELDS, "asset_id")
    if ([{key: row[key] for key in fields} for row in before["sections"]] != normalized["sections"]
            or any(normalized[key] != before[key] for key in PAGE_FIELDS if key in normalized)):
        event_authority.require(actor, target, EDIT_DETAILS)
    fields = ("slug", "title", "body", "starts_at", "ends_at", "track", "room", "speakers", "visibility")
    if ([{key: row[key] for key in fields} for row in normalized["sessions"]]
            != [{key: row[key] for key in fields} for row in before["sessions"]]):
        if not event_authority.can(actor, target, PUBLISH_SCHEDULE):
            raise ValidationError(gettext("Schedule changes require publish_schedule."))
    by_slug = {row["slug"]: row["session_id"] for row in before["sessions"]}
    if not event_authority.can(actor, target, PUBLISH_SCHEDULE) and any(
            row.get("session_id") is not None and str(row["session_id"]) != by_slug.get(row["slug"])
            for row in normalized["sessions"]):
        raise ValidationError({"session_id": gettext("Changing session identity requires publish_schedule.")})


def prepared_page_id():
    prepared = _prepared.get()
    return prepared.prepared_page_id if prepared is not None else None


@contextmanager
def prepared_copies(target):
    """Inside the locked operation: refuse a page that changed since preparation."""
    prepared = _prepared.get()
    if prepared is None or prepared.page_source != page_identity(current_page(target)):
        raise ValidationError({"revision": gettext("The website changed. Retry resource preparation.")})
    yield prepared
