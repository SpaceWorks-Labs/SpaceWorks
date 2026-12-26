"""Source gates and predeclared PII/account fences for existing event services."""
from django.utils.translation import gettext
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps
from inspect import signature

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.core.lock_order import lock_domain_parent, makerspace_write_boundary
from apps.core.makerspace_admission import tenant_roles
from apps.tenant_rls.context import tenant_context
from .models import Event, EventSeries
from .programme_locks import event_write_scopes, fences, lock_authority
from .services_series_collaboration import accepted_series_tenant_ids
from .staff_grant_locks import authority_sources
from .notice_admission import cover_commit_hooks, end_admission
from .runtime_admission import boundary_scope, declare_private_scope

_held = ContextVar("event_service_write_boundary", default=None)
SCOPE_RETRIES = 3


def _authority_declaration(resources):
    return {(resource._meta.label_lower, resource.pk): tuple(sorted(authority_sources(resource)[3]))
            for resource in resources}


@boundary_scope
@contextmanager
def read_boundary(target, *, actor, command, revalidate, context=None):
    """Admit private projections without preparing keys or opening a write transaction.

    A typed ``context["subject"]`` binds the read grant to that owner's rows (R26-2).
    """
    from .services_capabilities import admit_capabilities
    fresh = type(target).objects.select_related("makerspace").get(pk=target.pk)
    admit_capabilities(fresh, command, actor=actor, revalidate=revalidate, context={**(context or {}), "read_only": True})
    yield fresh


@boundary_scope
@contextmanager
def write_boundary(target, *, lock_only_tenants, pii_tenants, write_tenants, actor=None, account_ids=(), nowait_makerspaces=False,
                   additional_event_ids=(), allow_cross_tenant=False, paid_order_id=None, revalidate=None,
                   command="direct", capability_context=None, prepare_private=True):
    """Lock references, fence private dependencies, and admit writes. Nested calls reuse scope."""
    from .programme.commands import ProgrammeConflict
    from . import event_authority
    if paid_order_id is not None:
        from .services_preflight import require_paid_settlement
        require_paid_settlement(target, paid_order_id, actor)
    if actor is not None and paid_order_id is None:
        from .services_preflight import fresh_actor
        actor = fresh_actor(actor)
        if capability_context is not None:
            capability_context["actor"] = actor
    from .services_capabilities import admit_capabilities
    admit_capabilities(target, command, revalidate=revalidate, paid_order_id=paid_order_id, actor=actor, context=capability_context)

    is_series = isinstance(target, EventSeries)
    series_id = target.pk if is_series else Event.objects.values_list("series_id", flat=True).get(pk=target.pk)
    primary_ids = tuple(Event.objects.filter(series_id=series_id).order_by("pk").values_list("pk", flat=True)) if is_series else (target.pk,)
    event_ids = primary_ids
    if additional_event_ids:
        if is_series:
            raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
        requested_ids = set(primary_ids) | set(additional_event_ids)
        requested = Event.objects.filter(pk__in=requested_ids)
        if not allow_cross_tenant:
            requested = requested.filter(makerspace_id=target.makerspace_id)
        event_ids = tuple(requested.order_by("pk").values_list("pk", flat=True))
        if set(event_ids) != requested_ids:
            raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
    event_series = dict(Event.objects.filter(pk__in=event_ids).values_list("pk", "series_id")) if additional_event_ids else {}
    pii_tenants, accounts = set(pii_tenants), set(account_ids)
    write_tenants = set(write_tenants)
    series_partners = accepted_series_tenant_ids(series_id) if is_series else set()
    if is_series and capability_context:
        from .organization_audience import AUDIENCE, candidate_ids
        if capability_context.get("changes", {}).get("registration_audience") == AUDIENCE:
            from apps.organizations.audience import owned_space_ids
            pii_tenants.update(owned_space_ids(candidate_ids(target)))
    event_tenants, event_accounts, reference_tenants = {}, {}, set(lock_only_tenants) | series_partners
    if actor is not None:
        accounts.add(actor.pk)
    for event_id in event_ids:
        ts, ac, collaborators = event_write_scopes(event_id=event_id)
        event_tenants[event_id], event_accounts[event_id] = ts, ac
        pii_tenants.update(ts)
        accounts.update(ac)
        reference_tenants.update(collaborators)
    lock_tenants = reference_tenants | pii_tenants | write_tenants
    declaration = (tuple(sorted(pii_tenants)), tuple(sorted(accounts)))
    resources = [target] if is_series else list(Event.objects.filter(pk__in=event_ids).order_by("pk"))
    authority = _authority_declaration(resources)
    held = _held.get()
    if held is not None:
        if nowait_makerspaces:
            raise ProgrammeConflict("scope_changed", gettext("Start the decision as a fresh transaction."))
        if (not set(event_ids) <= held[0] or not pii_tenants <= set(held[1][0])
                or not accounts <= set(held[1][1]) or not lock_tenants <= held[2] or not write_tenants <= held[3]):
            raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
        declare_private_scope(event_ids, declaration[0], declaration[1])
        with ExitStack() as nested:
            cover_commit_hooks(nested, target)
            yield actor
        return
    declare_private_scope(event_ids, declaration[0], declaration[1])
    # Prepare broker material without provisioning a tenant key. Publish missing
    # keys only after locked admission, in the same rollback scope as the command.
    with ExitStack() as stack:
        if paid_order_id is not None:
            from apps.space_controls.write_policy import fanout_context
            settlement = stack.enter_context(ExitStack())
            settlement.enter_context(fanout_context("event_order_settlement"))
        from apps.encryption.preparation import prepare_tenants
        from apps.encryption.crypto import PiiUnavailable
        try:
            if prepare_private:
                with tenant_context(pii_tenants or {target.makerspace_id}, label="events.private_keys"):
                    publish_keys = stack.enter_context(prepare_tenants(
                        declaration[0], defer_creation=True, provision_tenants=write_tenants))
        except PiiUnavailable as exc:
            tenant_id = getattr(exc, "preparation_tenant_id", None)
            # Attribute preflight drift to its event internally.
            exc.preparation_event_id = next((pk for pk, ts in event_tenants.items() if tenant_id in ts), None)
            raise
        from .credentials.preparation import prepare_event_credentials
        if prepare_private:
            stack.enter_context(prepare_event_credentials(event_ids))
        from apps.encryption.write_fence import PiiWriteFenced

        def private_fences(boundary):
            try:
                with tenant_context(pii_tenants or {target.makerspace_id}, label="events.private_fences"):
                    boundary.enter_context(fences(tenant_ids=declaration[0], account_ids=declaration[1],
                                                  nowait=nowait_makerspaces))
            except PiiWriteFenced as exc:
                tenant_id = getattr(exc, "fence_tenant_id", None)
                account_id = getattr(exc, "fence_account_id", None)
                exc.preparation_event_id = next((pk for pk in event_ids
                    if tenant_id in event_tenants[pk] or account_id in event_accounts[pk]), None)
                raise

        stack.enter_context(makerspace_write_boundary(
            lock_tenants, role=tenant_roles(lock_tenants, write_tenants=write_tenants, pii_tenants=pii_tenants),
            pii_tenants=pii_tenants, no_key=False,
            nowait=nowait_makerspaces, before_rows=private_fences, paid_settlement=paid_order_id is not None,
        ))

        def parent_rows(rows):
            return lock_domain_parent(lock_tenants, rows, role="lock_only", strength="update", pii_tenants=())

        if additional_event_ids:
            series_ids = sorted({value for value in event_series.values() if value is not None})
            locked_series = list(parent_rows(EventSeries.objects.filter(pk__in=series_ids)))
            if len(locked_series) != len(series_ids):
                raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
        elif series_id:
            get_object_or_404(parent_rows(EventSeries.objects.all()), pk=series_id)
        if is_series and accepted_series_tenant_ids(series_id) != series_partners:
            raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))
        events = list(parent_rows(Event.objects.filter(pk__in=event_ids)))
        if not is_series and not any(event.pk == target.pk for event in events):
            raise NotFound()
        if additional_event_ids and {event.pk: event.series_id for event in events} != event_series:
            raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
        if is_series and tuple(Event.objects.filter(series_id=series_id).order_by("pk").values_list("pk", flat=True)) != primary_ids:
            raise ProgrammeConflict("scope_changed", gettext("Series occurrences changed. Retry the command."))
        for event in events:
            ts, ac, collaborators = event_write_scopes(event_id=event.pk)
            if (not ts <= pii_tenants or not ac <= accounts or not collaborators <= lock_tenants
                    or (not is_series and event.pk == target.pk and event.series_id != series_id)):
                raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))
        resources = [target] if is_series else events
        if _authority_declaration(resources) != authority:
            raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
        # All organization sources precede per-resource authority rows, including
        # batches whose events list shared organizations in different orders.
        from apps.organizations.models import Organization
        organization_ids = {pk for ids in authority.values() for pk in ids}
        list(Organization.objects.select_for_update().filter(pk__in=organization_ids).order_by("pk"))
        interactive = actor is not None and paid_order_id is None
        for resource in resources:
            actor = lock_authority(actor, resource)
        from .hackathons.admission_models import HackathonConfig
        from .hackathons.admission_transactions import lock_domain_parents
        for event in events:
            list(HackathonConfig.objects.select_for_update().filter(event=event).order_by("pk"))
            lock_domain_parents(event.pk)
        token = _held.set((set(event_ids), declaration, lock_tenants, write_tenants))
        stack.callback(_held.reset, token)
        if paid_order_id is not None:
            # Commit callbacks (including outbound delivery) inherit no new permit.
            stack.callback(settlement.close)
        if interactive and not event_authority._active(actor):
            raise PermissionDenied()
        if capability_context is not None:
            capability_context["actor"] = actor
        admit_capabilities(target, command, revalidate=revalidate, paid_order_id=paid_order_id,
                           actor=actor, context=capability_context)
        declare_private_scope(event_ids, declaration[0], declaration[1])
        if prepare_private and publish_keys is not None:
            with tenant_context(pii_tenants or {target.makerspace_id}, label="events.private_keys"):
                publish_keys()
        end_admission(stack, events[0] if events else target)
        yield actor


def require_declared_writes(tenant_ids):
    """Reject scope drift before a projection or a cascade can touch another tenant."""
    held = _held.get()
    if held is not None and not set(tenant_ids) <= held[3]:
        from .programme.commands import ProgrammeConflict
        raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))


def event_write(function=None, *, permission=False, paid_settlement=False, registration_owner=False, extra_writes=None):
    """Wrap existing signatures without changing their public service imports."""
    if function is None:
        return lambda callback: event_write(callback, permission=permission, paid_settlement=paid_settlement,
                                            registration_owner=registration_owner, extra_writes=extra_writes)
    parameters = signature(function)

    @wraps(function)
    def wrapped(*args, **kwargs):
        # A concurrent command (another member registering) can grow the event's
        # discovered scope between discovery and the lock. Nothing was written yet, so
        # an outermost command re-discovers and retries instead of failing with 409.
        from .programme.commands import ProgrammeConflict
        attempts = 1 if _held.get() is not None else SCOPE_RETRIES
        for attempt in range(attempts):
            try:
                return run(*args, **kwargs)
            except ProgrammeConflict as exc:
                if attempt + 1 == attempts or str(exc.detail.get("code")) != "scope_changed":
                    raise

    def run(*args, **kwargs):
        bound = parameters.bind(*args, **kwargs)
        values = bound.arguments
        target = next((values[key] for key in ("event", "registration", "series", "target") if key in values), None)
        if not isinstance(target, (Event, EventSeries)):
            target = Event.objects.get(pk=target.event_id)
        member, via = values.get("member"), values.get("via_makerspace")
        from .services_preflight import preflight
        paid_order_id = values["order_id"] if paid_settlement else None
        if paid_settlement:
            from .services_preflight import require_paid_settlement
            require_paid_settlement(target, paid_order_id, values.get("actor"))
        else:
            preflight(function, values, target, permission)
        host = target.makerspace_id
        writes = {host} if extra_writes is None else {host, *extra_writes(type(target).objects.get(pk=target.pk), values)}
        with write_boundary(target, actor=values.get("actor"), lock_only_tenants=(),
                            account_ids=(member.pk,) if member else (), pii_tenants=(host, via.pk) if via else (host,),
                            write_tenants=writes,
                            paid_order_id=paid_order_id, capability_context=values,
                            command=function.__module__.removeprefix("apps.events.") + "." + function.__name__,
                            revalidate=(None if paid_settlement else
                                lambda fresh: preflight(function, values, fresh, permission))):
            from apps.accounts.models import User
            from . import event_authority
            from apps.accounts.claim_sessions import carry_claim_context
            actor = values.get("actor")
            if actor is not None:
                if not paid_settlement and not event_authority._active(actor):
                    raise PermissionDenied()
                bound.arguments["actor"] = actor
            if member is not None:
                bound.arguments["member"] = carry_claim_context(member, User.objects.get(pk=member.pk))
            fresh = type(target).objects.select_related("makerspace").get(pk=target.pk)
            if paid_settlement:
                require_paid_settlement(fresh, paid_order_id, actor, locked=True)
            if values.get("registration") is not None:
                from .models import EventRegistration
                rows = EventRegistration.objects.filter(pk=values["registration"].pk, event=fresh)
                if registration_owner:
                    from apps.accounts.account_obligations import lock_obligation_owner
                    source = get_object_or_404(rows.select_related("member"))
                    owner = lock_obligation_owner(source.member)
                registration = get_object_or_404(rows.select_for_update())
                if registration_owner:
                    if registration.member_id != getattr(owner, "pk", None):
                        from .programme.commands import ProgrammeConflict
                        raise ProgrammeConflict("scope_changed", gettext("Write scope changed. Retry the whole command."))
                    registration.member = owner
                registration.event = fresh
                bound.arguments["registration"] = registration
                # Ownership and capabilities must use the locked holder/configuration.
                preflight(function, bound.arguments, fresh, permission)
            if permission is not False:
                event_authority.require(actor, fresh, permission)
            for key in ("event", "series", "target"):
                if key in values:
                    bound.arguments[key] = fresh
            return function(*bound.args, **bound.kwargs)
    from apps.encryption.events_admission import strict_entry
    return strict_entry(wrapped)
