"""Reimbursement command locks follow the repository order in apps.core.lock_order."""
from contextlib import contextmanager
from django.db import transaction
from apps.core.lock_order import lock_domain_parent, lock_makerspace_rows
from apps.core.makerspace_admission import tenant_roles
from apps.accounts.staff_identity import is_person, is_platform
from apps.accounts import rbac
from apps.accounts.account_kind_guards import require_member_account
from apps.accounts.claim_sessions import claim_context
from apps.accounts.reauthentication import binding, require_recent_reauth
from apps.encryption.tenant_preparation import deferred_tenant_key
from apps.encryption.tenant_preparation import prepare_tenant_key  # noqa: F401 - retained import contract
from apps.events import event_authority
from apps.events.contracts.providers import LockedContext
from apps.events.models import Event, EventSeries, EventCommandReceipt, EventCollaborator, EventRegistration, HackathonApplication
from apps.events.programme.commands import fingerprint
from apps.events.programme_locks import fences, lock_authority
from apps.events.runtime_admission import boundary_scope, declare_private_scope
from apps.events.staged_forms.transactions import Context, changed, require_outer
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.servability import is_servable
from apps.payments.event_payouts.authority import refuse_own
from apps.payments.event_payouts.errors import require
from apps.presence.guard import require_active_principal
from apps.tenant_migration.gate_runtime import boundary_tenant_write, assert_write_allowed

# Asking for money is the member's own act, also through the staff form; a colleague decides it.
OWN_STAFF_ACTIONS = frozenset({"staff_claim.file"})
# The event's one budget has no unit part: creating, changing and funding it needs the whole space (decision 2296).
WHOLE_SPACE_ACTIONS = frozenset({"programme.initialize", "programme.configure", "programme.crew_pool"})


def require_reimbursement_locked(space):
    return require_module_locked(space, "event_reimbursements")


def check_origin(request, event, *, owner=False):
    origin = origin_scoped_makerspace_id(request)
    if origin is None or origin == event.makerspace_id:
        return
    allowed = owner and (EventCollaborator.objects.filter(event=event, makerspace_id=origin, status="accepted").exists()
        or EventRegistration.objects.filter(event=event, member=request.user, registered_via_makerspace_id=origin).exists())
    require(allowed, "not_found", status=404)


def authorize(actor, event, *, owner=False, finance=False, permission=None, request=None, audience=True,
              whole_space=False):
    require(is_person(actor) or is_platform(actor), "full_session_required", status=403)
    require(claim_context(actor) is None, "full_session_required", status=403)
    require_active_principal(actor, event.makerspace)
    require(not actor.must_change_password, "full_session_required", status=403)
    if request is not None:
        require(getattr(request, "api_client", None) is None and getattr(request, "person_credential", None) is None,
                "full_session_required", status=403)
        binding(request)
        check_origin(request, event, owner=owner)
    if owner:
        require_member_account(actor)
        require(not MakerspaceMembership.objects.filter(user=actor, makerspace_id=event.makerspace_id)
                .exclude(status="active").exists(), "account_restricted", status=403)
        participation = EventRegistration.objects.filter(event=event, member=actor).exists() or \
            HackathonApplication.objects.filter(event=event, member=actor).exists()
        if not participation:
            require(event.is_public and event.status == "published" and is_servable(event.makerspace), "not_found", status=404)
        if not participation and audience:
            require_module(event.makerspace, "events")
            require_module(event.makerspace, "event_reimbursements")
            from apps.events.registration_access import require_registration_access
            origin = origin_scoped_makerspace_id(request) if request is not None else None
            via = Makerspace.objects.get(pk=origin) if origin is not None and origin != event.makerspace_id else None
            require_registration_access(event, actor, collaborative=via is not None, via=via)
    elif finance:
        require(rbac.can(actor, rbac.Action.VIEW_FINANCE, event.makerspace_id), "finance_required", status=403)
        if whole_space:
            require_space_wide(actor, event.makerspace_id, rbac.Action.VIEW_FINANCE)
        require(request is not None, "full_session_required", status=403)
        request.user = actor
        require_recent_reauth(request)
    else:
        event_authority.require(actor, event, permission)


@contextmanager
def prepared_boundary(makerspace_id):
    # The lock-only source boundary is held during broker/key preparation, but
    # no application row locks or domain transaction have started yet.
    with boundary_tenant_write(makerspace_id), deferred_tenant_key(makerspace_id) as publish:
        yield publish


@boundary_scope
@contextmanager
def command(*, event_id, actor, data, action, permission=None, owner=False,
            finance=False, request=None, account_ids=(), additional_event_ids=()):
    """``account_ids``: the people whose money this is. Staff steps must name them; see ``refuse_own``."""
    seed = Event.objects.select_related("makerspace").get(pk=event_id)
    event_ids = tuple(sorted({event_id, *additional_event_ids}))
    seeds = list(Event.objects.filter(pk__in=event_ids, makerspace_id=seed.makerspace_id).order_by("pk"))
    require(len(seeds) == len(event_ids), "not_found", status=404)
    series_ids = tuple(sorted({row.series_id for row in seeds if row.series_id}))
    from apps.events.services_preflight import fresh_actor
    actor = fresh_actor(actor)
    whole_space = action in WHOLE_SPACE_ACTIONS
    authorize(actor, seed, owner=owner, finance=finance, permission=permission, request=request, whole_space=whole_space)
    # Direct services need the same refusal before key creation as HTTP callers.
    from apps.makerspaces.module_registry import module_available
    extend_clock = finance and action.startswith("claim.extend:") and module_available("event_reimbursements")
    require_module(seed.makerspace, "events")
    if not extend_clock:
        require_module(seed.makerspace, "event_reimbursements")
    from apps.events.services_capabilities import admit_capabilities
    def revalidate(fresh):
        authorize(fresh_actor(actor), fresh, owner=owner, finance=finance, permission=permission, request=request,
                  whole_space=whole_space)
        require_module(fresh.makerspace, "events")
        if not extend_clock:
            require_module(fresh.makerspace, "event_reimbursements")
    # This is the same R boundary and Context as staged forms. Complete source
    # authority is rechecked before preparation and again under the domain locks.
    context = {"owner_member_id": actor.pk} if owner else {}
    admit_capabilities(seed, "staged_forms.transactions.command", revalidate=revalidate, actor=actor, context=context)
    assert_write_allowed(seed.makerspace_id)
    tenants = tuple(sorted({seed.makerspace_id, *EventCollaborator.objects.filter(event_id__in=event_ids,
        status="accepted").values_list("makerspace_id", flat=True)}))
    accounts = tuple(sorted(set((actor.pk, *account_ids))))
    digest = fingerprint({"action": action, "body": data})
    with prepared_boundary(seed.makerspace_id) as publish, transaction.atomic(), fences(
        tenant_ids=tenants, account_ids=accounts,
    ):
        roles = tenant_roles(tenants, write_tenants=(seed.makerspace_id,), pii_tenants=tenants)
        spaces = {row.pk: row for row in lock_makerspace_rows(tenants, role=roles)}
        list(lock_domain_parent(tenants, EventSeries.objects.filter(pk__in=series_ids), role="lock_only", strength="update"))
        locked_events = {row.pk: row for row in lock_domain_parent(
            tenants, Event.objects.filter(pk__in=event_ids), role="lock_only", strength="update")}
        require(all(row.pk in locked_events and locked_events[row.pk].makerspace_id == seed.makerspace_id
            and locked_events[row.pk].series_id == row.series_id for row in seeds), "scope_changed")
        event = locked_events[seed.pk]
        require((event.makerspace_id, event.series_id) == (seed.makerspace_id, seed.series_id), "scope_changed")
        current_tenants = tuple(sorted({event.makerspace_id, *EventCollaborator.objects.filter(event_id__in=event_ids,
            status="accepted").values_list("makerspace_id", flat=True)}))
        require(current_tenants == tenants, "scope_changed")
        space = spaces[event.makerspace_id]
        event.makerspace = require_module_locked(space, "events")
        if not extend_clock:
            require_reimbursement_locked(space)
        actor = lock_authority(actor, event)
        require(actor is not None, "account_inactive", status=403)
        authorize(actor, event, owner=owner, finance=finance, permission=permission, request=request)
        admit_capabilities(event, "staged_forms.transactions.command", revalidate=revalidate, actor=actor, context=context)
        declare_private_scope(event_ids, tenants, accounts)
        receipt = EventCommandReceipt.objects.filter(event=event, actor=actor,
            operation_uuid=data["operation_id"]).first()
        require(receipt is None or receipt.request_sha256 == digest, "idempotency_conflict")
        if receipt is None and not owner and action not in OWN_STAFF_ACTIONS:
            refuse_own(actor, *account_ids)
        clock_management = action.startswith("programme.") or extend_clock
        if not clock_management and receipt is None:
            from .config_models import ReimbursementProgramme
            programme = ReimbursementProgramme.objects.filter(event=event).first()
            require(programme is not None and programme.enabled and not programme.imported_paused, "reimbursement_unavailable")
        with publish():
            yield Context(event, actor, data, digest, LockedContext(event_id=event.pk,
                tenant_ids=tenants, account_ids=accounts), receipt)
