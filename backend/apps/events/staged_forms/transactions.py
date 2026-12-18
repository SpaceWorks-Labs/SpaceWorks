"""The R boundary: source, prepared crypto, fences, event, authority, R parents.

| INTERRUPTING (advances generation) | CONTINUING (preserves acknowledgement) |
| --- | --- |
| Cancel, payment lapse, staff remove, crew release | Create a registration or crew place, restore or reaccept the same participation |
| Transfer away from the actor | Approve, promote, or release a continuing decision |
| Withdraw, decline, expire, reject | Create, save (application_saved), or first submit the actor's own application |
| Reopen or invalidate a cohort, cancel the event's applications | Accept RSVP, confirm, check in, or correct attendance |
| Waitlist demotion that removes access to this stage | Waitlist placement that preserves access to this stage |
"""
from contextlib import contextmanager, nullcontext
from django.conf import settings
from dataclasses import dataclass, field
from django.db import transaction
from django.db.models import Q
from apps.accounts import rbac
from apps.accounts.account_kind_guards import require_member_account
from apps.accounts.claim_sessions import claim_context
from apps.makerspaces.models import MakerspaceMembership
from apps.accounts.reauthentication import require_recent_reauth
from apps.audit.services import record
from apps.encryption.tenant_preparation import deferred_tenant_key, prepare_tenant_key, tenant_key_context
from apps.events import event_authority
from apps.events.contracts.providers import LockedContext
from apps.events.member_standing import require_event_standing
from apps.events.models import Event, EventCommandReceipt, EventRegistration, HackathonApplication
from apps.events.programme.commands import fingerprint
from apps.events.services_core import lock_event_parent
from apps.events.programme_locks import fences, lock_authority
from apps.events.runtime_admission import boundary_scope, declare_private_scope
from apps.makerspaces.guards import require_module_locked
from apps.payments.event_payouts.errors import require
from apps.presence.guard import require_active_principal
from apps.tenant_migration.gate_runtime import boundary_tenant_write, assert_write_allowed
from .trigger_service import Participant, participation_generation, participation_history, participation_live
from .trigger_service import require_fresh_draft_participation, require_virtual_context, resolve_participant

DRAFT_RECEIPT_PARTICIPATION = "_participation"
DRAFT_ACK_FIELDS = ("id", "version", "state", "response_id", "response_version")


def is_draft_acknowledgement(reference):
    return isinstance(reference, dict) and reference.keys() - {DRAFT_RECEIPT_PARTICIPATION} == set(DRAFT_ACK_FIELDS)


def draft_acknowledgement(reference):
    return {field: reference[field] for field in DRAFT_ACK_FIELDS}


def draft_participation(assignment):
    subject = Participant(assignment.event, assignment.owner_member_id, assignment.registration, assignment.application)
    return {"registration_id": assignment.registration_id, "application_id": assignment.application_id,
            "generation": participation_generation(participation_history(assignment, subject)),
            "creation_operation_id": str(assignment.creation_operation_id) if assignment.creation_operation_id else None}


@dataclass
class Context:
    event: object
    actor: object
    data: dict = field(repr=False)
    digest: str
    locks: LockedContext
    receipt: object
    draft_read: dict | None = None

    @property
    def replay(self):
        reference = self.receipt.response_reference if self.receipt else self.draft_read
        if is_draft_acknowledgement(reference):
            return draft_acknowledgement(reference)
        return reference

    def cas(self, row, expected=None):
        require(row.version == (self.data["expected_version"] if expected is None else expected),
                "stale_version", current_version=row.version)

    def finish(self, row, *, bind_draft=False, **extra):
        reference = {"id": str(row.pk) if not isinstance(row.pk, int) else row.pk,
                     "version": row.version, "state": getattr(row, "state", "configured"), **extra}
        stored = {**reference, DRAFT_RECEIPT_PARTICIPATION: draft_participation(row)} if bind_draft else reference
        EventCommandReceipt.objects.create(event=self.event, actor=self.actor,
            operation_uuid=self.data["operation_id"], request_sha256=self.digest,
            response_reference=stored)
        return draft_acknowledgement(reference) if bind_draft else reference

    def audit(self, action, row, **meta):
        record(self.actor, action, makerspace=self.event.makerspace, target=row, meta=meta)


@boundary_scope
@contextmanager
def command(*, event_id, actor, data, action, permission=None, owner=False,
            finance=False, request=None, account_ids=(), virtual=False, replay_only=False, expected_scope=None):
    seed = Event.objects.select_related("makerspace").get(pk=event_id)
    require(expected_scope is None or (seed.makerspace_id, seed.series_id) == expected_scope, "scope_changed")
    from apps.events.services_preflight import fresh_actor
    actor = fresh_actor(actor)
    draft_stage_id = action.partition(":")[2] if owner and action.startswith("stage.draft:") else None

    def admit_owner(event, actor):
        if draft_stage_id:
            require_event_standing(actor, event)
        owner_subject(event, actor, action)
        owner_admission(event, actor, virtual=virtual, draft_stage_id=draft_stage_id, operation_id=data["operation_id"])

    if owner:
        admit_owner(seed, actor)
    if finance:
        require(request is not None and request.user.pk == actor.pk, "full_session_required", status=403)
        require_recent_reauth(request)
        require(rbac.can(actor, rbac.Action.VIEW_FINANCE, seed.makerspace_id), "finance_required", status=403)
    elif not owner:
        event_authority.require(actor, seed, permission)
    from apps.makerspaces.guards import require_module
    require_module(seed.makerspace, "events")
    from apps.events.services_capabilities import admit_capabilities
    def revalidate(fresh):
        live = fresh_actor(actor)
        if owner:
            admit_owner(fresh, live)
        elif finance:
            require_recent_reauth(request)
            require(rbac.can(live, rbac.Action.VIEW_FINANCE, fresh.makerspace_id), "finance_required", status=403)
        else:
            event_authority.require(live, fresh, permission)
    context = {"owner_member_id": actor.pk, "read_only": replay_only} if owner else {}
    admit_capabilities(seed, "staged_forms.transactions.command", revalidate=revalidate, actor=actor, context=context)
    assert_write_allowed(seed.makerspace_id)
    accounts = tuple(sorted(set((actor.pk, *account_ids))))
    digest = fingerprint({"action": action, "body": data})
    keys = nullcontext(nullcontext) if replay_only else prepared_keys(seed.makerspace_id, defer_creation=True)
    with boundary_tenant_write(seed.makerspace_id), keys as publish, transaction.atomic(), fences(
        tenant_ids=(seed.makerspace_id,), account_ids=accounts,
    ):
        require_module_locked(seed.makerspace_id, "events")
        event = lock_event_parent(seed).first()
        require(event is not None, "scope_changed")
        actor = lock_authority(actor, event)
        require(actor is not None, "account_inactive", status=403)
        if owner:
            admit_owner(event, actor)
            require(event.status != "cancelled", "event_cancelled")
        elif finance:
            require(rbac.can(actor, rbac.Action.VIEW_FINANCE, event.makerspace_id), "finance_required", status=403)
            request.user = actor
            require_recent_reauth(request)
        else:
            event_authority.require(actor, event, permission)
        admit_capabilities(event, "staged_forms.transactions.command", revalidate=revalidate, actor=actor, context=context)
        declare_private_scope((event.pk,), (event.makerspace_id,), accounts)
        receipt = EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=data["operation_id"]).first()
        from .inline_submission import signup_draft_acknowledgement
        draft_read = (signup_draft_acknowledgement(event, actor, draft_stage_id, data, digest=digest, receipt=receipt)
                      if draft_stage_id else None)
        if draft_read is not None:
            receipt = None
        elif draft_stage_id:
            require(receipt is None, "idempotency_conflict")
            require_fresh_draft_participation(event, actor, draft_stage_id)
        require(receipt is None or receipt.request_sha256 == digest, "idempotency_conflict")
        with nullcontext() if draft_read is not None else publish():
            yield Context(event, actor, data, digest,
                LockedContext(event_id=event.pk, tenant_ids=(event.makerspace_id,), account_ids=accounts), receipt, draft_read)


def owner_admission(event, actor, *, virtual=False, draft_stage_id=None, operation_id=None):
    require_member_account(actor)
    require_active_principal(actor, event.makerspace)
    require(claim_context(actor) is None, "full_session_required", status=403)
    virtual_replay = False
    if draft_stage_id:
        from .inline_submission import has_virtual_draft_receipt
        virtual_replay = has_virtual_draft_receipt(event, actor, operation_id)
    require(virtual or virtual_replay or EventRegistration.objects.filter(event=event, member=actor).exists() or
            HackathonApplication.objects.filter(event=event, member=actor).exists(),
            "not_found" if draft_stage_id else "canonical_participation_required", status=404 if draft_stage_id else 409)
    require(not MakerspaceMembership.objects.filter(user=actor, makerspace=event.makerspace)
        .exclude(status="active").exists(), "account_restricted", status=403)
    if virtual and not virtual_replay and not EventRegistration.objects.filter(event=event, member=actor,
            status__in=("registered", "attended", "pending_approval", "waitlisted")).exists():
        if draft_stage_id:
            require_fresh_draft_participation(event, actor, draft_stage_id)
        require_virtual_context(event, actor)


def owner_subject(event, actor, action, *, stage_form_id=None):
    """Addressed form/file ownership is metadata, never decrypted response content."""
    verb, _, target = action.partition(":")
    if verb.startswith("stage_response."):
        from .response_models import StageFormResponse
        require(StageFormResponse.objects.filter(event=event, pk=target, owner_member=actor).exists(),
                "not_found", status=404)
    elif verb == "stage_file.create":
        from .response_models import StageFormAssignment
        require(StageFormAssignment.objects.filter(event=event, stage_form_id=target, owner_member=actor).exists(),
                "not_found", status=404)
    elif verb in {"stage_file.complete", "stage_file.delete"}:
        from .upload_models import StageFormAsset
        assets = StageFormAsset.objects.filter(event=event, pk=target, owner_member=actor)
        if stage_form_id is not None:
            assets = assets.filter(assignment__stage_form_id=stage_form_id)
        require(assets.exists(), "not_found", status=404)
    elif verb == "stage.draft":
        from .definition_models import EventStageForm
        require(EventStageForm.objects.filter(event=event, pk=target, state="published").exists(),
                "not_found", status=404)
    elif target:
        raise RuntimeError("Undeclared owner stage command.")


def visible_draft_responses(event, actor):
    from .response_models import StageFormResponse

    return StageFormResponse.objects.filter(event=event, owner_member=actor,
        assignment__event=event, assignment__owner_member=actor,
        assignment__stage_form__event=event, assignment__stage_form__state="published",
    ).filter(
        Q(assignment__registration__isnull=True) | Q(assignment__registration__member=actor),
        Q(assignment__application__isnull=True) | Q(assignment__application__member=actor),
    ).exclude(state="withdrawn").exclude(assignment__state="cancelled")


def require_draft_replay(event, actor, receipt, *, stage_form_id):
    from apps.audit.models import AuditLog
    from .inline_submission import require_draft_binding
    reference = receipt.response_reference
    response = visible_draft_responses(event, actor).filter(
        pk=reference["response_id"], assignment_id=reference["id"],
    ).select_related("assignment__stage_form", "assignment__registration", "assignment__application").first()
    require(response is not None, "not_found", status=404)
    assignment, bound = response.assignment, reference.get(DRAFT_RECEIPT_PARTICIPATION, {})
    subject = resolve_participant(event=event, owner_id=actor.pk)
    require(isinstance(bound, dict) and participation_live(subject), "not_found", status=404)
    require_draft_binding(response, subject, receipt, bound, actor)
    history = participation_history(assignment, subject)
    generation = bound.get("generation")
    # Old receipts stored the last lifecycle ID, which can also bound interrupting IDs.
    later = history.filter(pk__gt=generation) if generation is not None else history.filter(created_at__gt=receipt.created_at)
    require(not later.exists(), "not_found", status=404)
    reopenings = AuditLog.objects.filter(makerspace_id=event.makerspace_id, target_type=assignment._meta.label_lower,
        target_id=str(assignment.pk), action="event.stage_form.reopened",
        meta__reason_code="participation_resumed").filter(
            Q(meta__assignment_version__gt=reference["version"])
            | Q(meta__assignment_version__isnull=True, created_at__gt=receipt.created_at))
    require(not reopenings.exists(), "not_found", status=404)
    require(str(assignment.stage_form_id) == str(stage_form_id), "operation_conflict")


def changed(row, **values):
    for key, value in values.items():
        setattr(row, key, value)
    row.version += 1
    row.save()
    return row


def require_outer(locks, event):
    from apps.events.programme_locks import assert_lock_context
    assert_lock_context(locks)
    require(locks.event_id == event.pk and event.makerspace_id in locks.tenant_ids, "invalid_subject", status=404)


def lock_stage_parents(*, event, owner_ids):
    """Acquire the entire known R prefix before a multi-assignment loop."""
    from .definition_models import EventStageForm
    from .response_models import StageFormAssignment, StageFormResponse
    list(EventStageForm.objects.select_for_update().filter(event=event).order_by("pk").values_list("pk", flat=True))
    rows = StageFormAssignment.objects.filter(event=event, owner_member_id__in=owner_ids)
    ids = list(rows.select_for_update().order_by("pk").values_list("pk", flat=True))
    list(StageFormResponse.objects.select_for_update().filter(assignment_id__in=ids).order_by("pk").values_list("pk", flat=True))


def replay_before_prepare(*, event, actor, data, action):
    """Authorized read hint only; mutation command rechecks under its event lock."""
    from apps.events.services_preflight import fresh_actor
    actor = fresh_actor(actor)
    event = Event.objects.select_related("makerspace").get(pk=event.pk)
    owner_subject(event, actor, action)
    owner_admission(event, actor, virtual=True)
    from apps.makerspaces.guards import require_module
    require_module(event.makerspace, "events")
    assert_write_allowed(event.makerspace_id)
    receipt = EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=data["operation_id"]).first()
    require(receipt is None or receipt.request_sha256 == fingerprint({"action": action, "body": data}), "idempotency_conflict")
    return receipt.response_reference if receipt else None


@contextmanager
def prepared_keys(tenant_id, *, defer_creation=False, mandatory=False):
    # Enter AFTER the lock-only source boundary but BEFORE transaction.atomic.
    if defer_creation and (settings.PII_ENCRYPTION_ENABLED or mandatory):
        with deferred_tenant_key(tenant_id) as publish:
            yield publish
    elif settings.PII_ENCRYPTION_ENABLED:
        with tenant_key_context(prepare_tenant_key(tenant_id)):
            yield
    else:
        yield nullcontext
