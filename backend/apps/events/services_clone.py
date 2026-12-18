"""Explicit event clone adapter; identities and participation never travel."""

from django.utils.translation import gettext
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.conf import settings

from apps.core.lock_order import lock_domain_parent
from apps.events import event_authority
from apps.events.event_permissions import EDIT_DETAILS
from apps.events.models import Event, EventFeedbackSurvey, EventSeries, EventTicketType
from apps.events.services import EVENT_FIELDS, INHERITABLE_FIELDS, _audit, _locked_event, _validate
from apps.inventory import public_image_storage
from apps.events.programme_locks import fences, lock_authority
from apps.events.contracts.providers import LockedContext
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.resource_clone import (
    OwnedImage, bounded_children, copy_fields,
)
from apps.makerspaces.event_asset_transaction import event_asset_transaction

from .ticketing import TICKET_FIELDS


SURVEY_FIELDS = ("title", "thank_you_text", "questions")


def duplicate_event(event, *, actor, attach_series=False):
    # Decision #86: the events programme prepares authority, scope, tenant keys and
    # design artwork before any lock and pre-allocates the clone page key; the Pages
    # engine then reserves/journals the cover and page images and replays the locked
    # graph, so both programmes' guarantees hold.
    from .clone_preparation import prepare
    with prepare(event, actor) as prepared:
        return event_asset_transaction(
            lambda assets: _duplicate_event(event, actor, attach_series, assets, prepared),
            page_id=prepared.prepared_page_id)


def _duplicate_event(event, actor, attach_series, assets, prepared):
    with fences(tenant_ids=prepared.tenant_ids, account_ids=prepared.account_ids):
        return _duplicate_fenced(event, actor, attach_series, assets, prepared)


def _duplicate_fenced(event, actor, attach_series, assets, prepared):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(event.makerspace_id)
    # Series mutations lock the series before occurrences. Preserve that order
    # even for standalone copies using an inherited series cover image.
    series_id = Event.objects.values_list("series_id", flat=True).get(pk=event.pk)
    series = (lock_domain_parent((event.makerspace_id,), EventSeries.objects.all(), role="write", strength="update").get(pk=series_id)
              if series_id else None)
    source = _locked_event(event.pk)
    if source.series_id != series_id:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({"revision": gettext("The source series changed. Retry the copy.")})
    from .clone_preparation import revalidate
    revalidate(source, prepared)
    source.makerspace = require_module_locked(source.makerspace, "events")
    actor = lock_authority(actor, source)
    from .website_visibility import effective_page
    if effective_page(source) is not None:
        from apps.makerspaces.public_page_authority import reject_platform
        reject_platform(actor, tenant=True)
    event_authority.require(actor, source, EDIT_DETAILS)
    # Standalone copies inherit neither scoped grants nor organizers. Only
    # tenant managers retain authority over the resulting draft.
    event_authority.require_tenant(actor, source.makerspace)
    from apps.managed_hosting.space_quotas import check_space_quota
    check_space_quota(source.makerspace, "events_monthly", adding=1)
    assets.watch("source_event", source)
    assets.watch("source_series", series)
    assets.watch("source_tickets", bounded_children(source.ticket_types.order_by("pk").values()))
    assets.watch("source_surveys", list(EventFeedbackSurvey.objects.filter(event=source).order_by("pk").values()))
    # A copy keeps who can find it and how people attend, but starts live: an offline
    # page is a decision about the source, and a join link is per occurrence.
    values = copy_fields(source, (EVENT_FIELDS - {"page_state"}) | {"badge_template", "timezone_name", "delivery_mode"})
    values["title"] = source.title[:193].rstrip() + " (copy)"
    clone = Event(makerspace=source.makerspace, created_by=actor,
                  organization_admission_blocked=source.organization_admission_blocked, **values)
    attachment = None
    if attach_series:
        if not source.series_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"attach_series": gettext("The source has no series.")})
        event_authority.require(actor, series, None)
        local_start = source.starts_at.astimezone(ZoneInfo(series.recurrence_timezone))
        attachment = {
            "series": series, "series_revision": series.revision,
            "series_occurrence_key": f"copy{uuid4().hex[:16]}:{local_start:%Y%m%dT%H%M%S}",
            "series_override_fields": sorted(INHERITABLE_FIELDS),
        }
    from .registration_access import validate_event_audience
    validate_event_audience(clone)
    key = source.image_key
    source_prefix = f"event/{source.makerspace_id}/"
    if source.series_id and "image_key" not in (source.series_override_fields or []):
        key = series.image_key
        source_prefix = f"event-series/{series.makerspace_id}/"
    clone.image_key = assets.copy_image(source.makerspace, OwnedImage(
        source_key=key, source_prefix=source_prefix,
        destination_prefix=f"event/{source.makerspace_id}/",
        max_bytes=settings.PUBLIC_IMAGE_MAX_BYTES,
    ), storage=public_image_storage, journal_page=source)
    _validate(clone)
    clone.pk = assets.identities.get("event")
    clone.save(force_insert=True)
    assets.remember("event", clone.pk)
    from .contracts.clone_registration import copy_programme_locked
    copy_programme_locked(source=source, target=clone, actor=actor,
        locks=LockedContext(event_id=clone.pk, tenant_ids=prepared.tenant_ids, account_ids=prepared.account_ids))
    for ticket in bounded_children(source.ticket_types.all()):
        child = EventTicketType(event=clone, makerspace=clone.makerspace,
                                **copy_fields(ticket, TICKET_FIELDS))
        _validate(child)
        child.save()
    survey = EventFeedbackSurvey.objects.select_for_update().filter(event=source).first()
    if survey is not None and not survey.is_open:
        EventFeedbackSurvey.objects.create(event=clone, **copy_fields(survey, SURVEY_FIELDS))
    from .certificates.clone_designs import copy_designs_locked
    copy_designs_locked(source=source, target=clone, actor=actor, prepared=prepared.designs)
    from .website_copy import copy_page
    copy_page(source, clone, copies=assets)
    # Materialize the private override before attachment: its window may be
    # deliberately shorter than the inherited series programme.
    if attachment:
        for field, value in attachment.items():
            setattr(clone, field, value)
        _validate(clone)
        clone.save(update_fields=[*attachment, "updated_at"])
    if assets.phase == "finalize" or not assets.plans:
        _audit(clone, actor, "event.duplicated", clone, {"source_event_id": source.pk})
    return clone
