"""R's half of G's outer submit bridge; never opens a second transaction.

G checks its outer replay first, prepares base/R forms, calls validate_conflicts,
then invokes bind_locked after its canonical registration/application writes.
Any failure propagates through G's outer atomic block, including intent/notice
or final receipt failure. No HTTP input is accepted as pending binding proof.
"""
from dataclasses import dataclass, field
from types import SimpleNamespace
from uuid import UUID
from django.db import connection
from django.db.models import Q
from apps.accounts.saved_details.intents import validate_form_save_conflicts
from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.events.contracts.form_operations import child_form_operation_id
from apps.events.contracts.subjects import StageResponseSubject
from apps.events.models import EventCommandReceipt
from apps.payments.event_payouts.errors import require
from .definition_models import EventStageForm
from .policy import require_stage_schema, validate_draft_definition
from .publication import live_revision
from .response_models import StageFormAssignment, StageFormResponse
from .response_workflow import prepare, submit_locked
from .stage_workflow import activate_locked
from .transactions import require_outer, lock_stage_parents
from .trigger_service import Participant, _assignment_changes, applicable, participation_live, resolve_participant, same_participant
from .trigger_service import require_fresh_draft_participation, require_virtual_context


@dataclass(frozen=True)
class PreparedStage:
    definition_id: int
    definition_version: int
    form_revision_id: int
    prepared: object = field(repr=False)
    assignment_version: int | None = None
    response_version: int | None = None


def prepare_inline(*, event, actor, outer_operation_id, stage_forms):
    require(not connection.in_atomic_block, "prepare_outside_transaction")
    from apps.accounts.account_kind_guards import require_member_account
    from apps.presence.guard import require_active_principal
    from apps.makerspaces.guards import require_module
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    require_member_account(actor)
    require_active_principal(actor, event.makerspace)
    require_module(event.makerspace, "events")
    assert_write_allowed(event.makerspace_id)
    require(isinstance(stage_forms, list) and len(stage_forms) <= 50, "invalid_stage_forms", status=400)
    ids = [item.get("stage_form_id") for item in stage_forms if isinstance(item, dict)]
    require(len(ids) == len(stage_forms) and all(type(pk) is int and pk > 0 for pk in ids)
        and len(set(ids)) == len(ids), "invalid_stage_forms", status=400)
    result = []
    for item in sorted(stage_forms, key=lambda value: value["stage_form_id"]):
        require(not set(item) - {"stage_form_id", "form", "answers", "derivations", "save_choices",
                                 "saved_detail_versions", "event_date_revision"}, "invalid_stage_forms", status=400)
        definition = EventStageForm.objects.get(pk=item["stage_form_id"], event=event, state="published")
        require(definition.stage == "application", "stage_not_inline", status=400)
        slot = f"stage:{definition.pk}"
        child = child_form_operation_id(outer_operation_id, event_id=event.pk, owner_id=actor.pk, slot=slot)
        subject = StageResponseSubject(event_id=event.pk, owner_member_id=actor.pk, creation_operation_id=child)
        candidate = applicable(definition, Participant(event, actor.pk, creation_operation_id=child))
        require(candidate is not None, "stage_not_applicable")
        assignment = StageFormAssignment.objects.filter(stage_form=definition, owner_member=actor).first()
        if assignment:
            require(assignment.creation_operation_id == child and assignment.registration_id is None
                and (assignment.application_id is None or assignment.application.state == "draft"), "stage_assignment_exists")
        response = SimpleNamespace(pk=None, owner_member_id=actor.pk, event_id=event.pk, event=event,
            form_revision=live_revision(definition), assignment=assignment)
        prepared = prepare(response=response, actor=actor, data=item, operation_id=child,
                           outer_operation_id=outer_operation_id, slot=slot, subject=subject)
        result.append(PreparedStage(definition.pk, definition.version, response.form_revision.pk, prepared,
            assignment.version if assignment else None, assignment.response.version if assignment else None))
    return tuple(result)


def validate_conflicts(prepared_stages, *, base_forms=None):
    forms = dict(base_forms or {})
    for item in prepared_stages:
        value = item.prepared
        forms[value.slot] = (value.save_input, value.validated.save_choices, value.validated.saved_detail_versions)
    validate_form_save_conflicts(forms)


def bind_locked(*, event, actor, registration, application, prepared_stages, locks, operation_id=None):
    require_outer(locks, event)
    require(registration.event_id == event.pk and registration.member_id == actor.pk, "invalid_subject")
    require(application is None or (application.event_id == event.pk and application.member_id == actor.pk
        and application.registration_id == registration.pk), "invalid_subject")
    participant = Participant(event, actor.pk, registration, application)
    required = tuple(EventStageForm.objects.filter(event=event, state="published", stage="application", required=True))
    omitted = _matching_optional_drafts(participant, operation_id)
    if not (prepared_stages or required or omitted):
        return {}
    require(actor.pk in locks.account_ids, "owner_fence_required")
    lock_stage_parents(event=event, owner_ids=(actor.pk,))
    definitions = {row.pk: row for row in EventStageForm.objects.select_for_update().filter(
        event=event, pk__in=[item.definition_id for item in prepared_stages]).order_by("pk")}
    operations, statuses = {}, []
    for item in prepared_stages:
        definition, prepared = definitions[item.definition_id], item.prepared
        require(definition.version == item.definition_version and live_revision(definition).pk == item.form_revision_id,
                "form_revision_changed")
        subject = Participant(event, actor.pk, registration, application, prepared.operation_id)
        assignment = activate_locked(definition=definition, subject=subject, locks=locks)
        require(assignment is not None and assignment.creation_operation_id == prepared.operation_id, "invalid_subject")
        assignment = StageFormAssignment.objects.select_for_update().get(pk=assignment.pk)
        require(item.assignment_version is None and assignment.version == 1 or item.assignment_version == assignment.version,
                "stale_assignment_version")
        require(assignment.registration_id in (None, registration.pk) and assignment.application_id in (
            None, application.pk if application else None), "invalid_subject")
        if assignment.registration_id is None:
            _bind_virtual_draft(assignment, participant)
        response = StageFormResponse.objects.select_for_update().get(assignment=assignment)
        require(item.response_version is None and response.version == 1 or item.response_version == response.version,
                "stale_response_version")
        result = submit_locked(event=event, actor=actor, response=response, assignment=assignment, prepared=prepared,
            data={"expected_version": response.version, "expected_assignment_version": assignment.version}, locks=locks)
        operations[prepared.slot] = {"operation_id": str(prepared.operation_id), "kind": "stage_response", "subject_id": response.pk}
        statuses.extend(result["form_save_intents"])
    # Required applicable forms omitted by the caller cannot leave a partial signup.
    for row in required:
        if applicable(row, participant):
            require(row.pk in definitions, "stage_incomplete", stage_form_ids=[row.pk])
    for assignment in omitted:
        if assignment.stage_form_id not in definitions:
            _bind_virtual_draft(assignment, participant)
    return {"form_operations": operations, "form_save_intents": statuses} if prepared_stages or required else {}


def has_virtual_draft_receipt(event, actor, operation_id):
    """A read hint for owner admission. Replay checks the original draft under the event lock."""
    from .transactions import is_draft_acknowledgement, visible_draft_responses

    reference = EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=operation_id,
    ).values_list("response_reference", flat=True).first()
    if not is_draft_acknowledgement(reference):
        return False
    responses = visible_draft_responses(event, actor).filter(pk=reference["response_id"], assignment_id=reference["id"])
    return _virtual_signup_drafts(responses, event).exists()


def _virtual_signup_drafts(responses, event):
    return responses.filter(assignment__registration__isnull=True, assignment__creation_operation_id__isnull=False).filter(
        Q(assignment__application__isnull=True) | Q(assignment__application__event=event,
            assignment__application__state="draft", assignment__application__submitted_at__isnull=True,
            assignment__application__registration__isnull=True))


def _matching_optional_drafts(subject, operation_id):
    from .lifecycle import frozen_policy

    if not isinstance(operation_id, UUID):
        return ()
    rows = StageFormAssignment.objects.filter(event=subject.event, owner_member_id=subject.owner_member_id,
        registration__isnull=True, creation_operation_id__isnull=False, imported_paused=False,
        stage_form__event=subject.event, stage_form__state="published", stage_form__stage="application",
        response__event=subject.event, response__owner_member_id=subject.owner_member_id,
        response__state__in=("draft", "locked"), response__current_submitted_revision__isnull=True,
    ).exclude(state="cancelled").select_related("stage_form").order_by("pk")
    application_id = subject.application.pk if subject.application else None
    return tuple(row for row in rows if row.application_id in (None, application_id)
        and row.creation_operation_id == child_form_operation_id(operation_id, event_id=subject.event.pk,
            owner_id=subject.owner_member_id, slot=f"stage:{row.stage_form_id}")
        and not frozen_policy(row).required and not _assignment_changes(row, subject).exists())


def _bind_virtual_draft(assignment, subject):
    assignment.registration, assignment.application = subject.registration, subject.application
    assignment.save(update_fields=["registration", "application"])
    response_id = StageFormResponse.objects.values_list("pk", flat=True).get(assignment=assignment)
    record(assignment.owner_member, "event.stage_form.draft_bound", makerspace=subject.event.makerspace,
           target=assignment, meta={"registration_id": assignment.registration_id,
                                    "application_id": assignment.application_id,
                                    "creation_operation_id": str(assignment.creation_operation_id),
                                    "response_id": response_id})


def _binding_audits(response, event):
    assignment = response.assignment
    return AuditLog.objects.filter(makerspace_id=event.makerspace_id, actor_id=assignment.owner_member_id,
        target_type=assignment._meta.label_lower, target_id=str(assignment.pk), action="event.stage_form.draft_bound",
        meta__registration_id=assignment.registration_id, meta__application_id=assignment.application_id,
    ).filter(Q(meta__creation_operation_id=str(assignment.creation_operation_id)) | ~Q(meta__has_key="creation_operation_id"),
        Q(meta__response_id=response.pk) | Q(~Q(meta__has_key="response_id"), created_at__gte=response.created_at))


def require_draft_binding(response, subject, receipt, bound, actor):
    assignment = response.assignment
    require(same_participant(assignment, subject), "not_found", status=404)
    if assignment.registration_id and bound.get("registration_id") is None and bound.get("creation_operation_id"):
        require(assignment.creation_operation_id and bound["creation_operation_id"] == str(assignment.creation_operation_id)
            and bound.get("application_id") in (None, assignment.application_id), "not_found", status=404)
        require(_signup_proves_binding(response, receipt, subject), "not_found", status=404)
    elif bound:
        require(all(bound.get(name) == value for name, value in (
            ("registration_id", assignment.registration_id), ("application_id", assignment.application_id),
            ("creation_operation_id", str(assignment.creation_operation_id) if assignment.creation_operation_id else None),
        )), "not_found", status=404)
    if _virtual_signup_drafts(StageFormResponse.objects.filter(pk=response.pk, event=subject.event), subject.event).exists():
        require_fresh_draft_participation(subject.event, actor, assignment.stage_form_id)
        require_virtual_context(subject.event, actor)


def _signup_proves_binding(response, draft_receipt, subject):
    assignment, event = response.assignment, subject.event
    opened_at = draft_receipt.created_at
    if opened_at >= subject.registration.created_at:
        return False
    if _binding_audits(response, event).filter(created_at__gte=opened_at).exists():
        return True
    first_submit = response.submitted_revisions.filter(revision=1, submitted_by_id=response.owner_member_id).values_list(
        "submitted_at", flat=True).first()
    if not first_submit or subject.registration.created_at > first_submit:
        return False
    if subject.application is not None:
        submitted_at = subject.application.submitted_at
        return submitted_at is not None and opened_at < submitted_at <= first_submit
    return AuditLog.objects.filter(makerspace_id=event.makerspace_id, actor_id=response.owner_member_id,
        action="event.registration_created", target_type="events.eventregistration",
        target_id=str(assignment.registration_id), created_at__gte=first_submit).exists()


SUBMITTED_DRAFT = Q(state="submitted") | Q(assignment__state="completed") | Q(current_submitted_revision__isnull=False)


def signup_draft_candidates(event, actor):
    from .transactions import visible_draft_responses

    return visible_draft_responses(event, actor).filter(
        Q(assignment__registration__isnull=False) | Q(assignment__application__isnull=False),
        SUBMITTED_DRAFT | Q(assignment__registration__isnull=False, assignment__creation_operation_id__isnull=False),
    )


def signup_draft_acknowledgement(event, actor, stage_form_id, data, *, digest, receipt):
    from .transactions import draft_acknowledgement, is_draft_acknowledgement, require_draft_replay

    if receipt and is_draft_acknowledgement(receipt.response_reference):
        require_draft_replay(event, actor, receipt, stage_form_id=stage_form_id)
        require(receipt.request_sha256 == digest, "idempotency_conflict")
        return draft_acknowledgement(receipt.response_reference)

    response = signup_draft_candidates(event, actor).filter(assignment__stage_form_id=stage_form_id).annotate(
        submitted=SUBMITTED_DRAFT).select_related("assignment__stage_form__current_revision").defer("answers_snapshot").first()
    if response is None:
        return None
    assignment = response.assignment
    subject = resolve_participant(event=event, owner_id=actor.pk)
    if (not participation_live(subject) or not same_participant(assignment, subject)
            or _assignment_changes(assignment, subject).exists()):
        return None
    # Optional drafts carried through signup are still open and have a binding audit.
    if not response.submitted and not _binding_audits(response, event).exists():
        return None
    if receipt is not None:
        require_signup_receipt(receipt, response, subject)
    definition = assignment.stage_form
    validate_draft_definition(definition, data)
    if (creation := data.get("creation_operation_id")) and (receipt is None or receipt.operation_uuid != creation):
        signup = EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=creation).first()
        require(signup is not None, "operation_conflict")
        require_signup_receipt(signup, response, subject)
    require_stage_schema(live_revision(definition).schema)
    return {"id": assignment.pk, "version": assignment.version, "state": assignment.state,
            "response_id": response.pk, "response_version": response.version}


def require_signup_receipt(receipt, response, subject):
    reference = receipt.response_reference
    assignment, event = response.assignment, subject.event
    slot = f"stage:{assignment.stage_form_id}"
    child = child_form_operation_id(receipt.operation_uuid, event_id=event.pk, owner_id=subject.owner_member_id, slot=slot)
    require(isinstance(reference, dict), "idempotency_conflict")
    if reference.get("kind") == "application":
        require(subject.application and reference.get("id") == subject.application.pk
                and assignment.creation_operation_id == child, "operation_conflict")
        operations = reference.get("inline", {}).get("form_operations", {})
        if slot in operations:
            require(operations[slot] == {"kind": "stage_response", "subject_id": response.pk, "operation_id": str(child)},
                    "operation_conflict")
        else:  # An optional draft can be bound without an inline submission entry.
            require(_binding_audits(response, event).filter(created_at__gte=receipt.created_at).exists(), "operation_conflict")
        return
    require("registration_id" in reference and "kind" not in reference, "idempotency_conflict")
    require(subject.registration and reference["registration_id"] == subject.registration.pk
            and assignment.creation_operation_id == child, "operation_conflict")
    signup = AuditLog.objects.filter(makerspace_id=event.makerspace_id, actor_id=subject.owner_member_id,
        target_type="events.eventregistration", target_id=str(subject.registration.pk), created_at__lte=receipt.created_at,
        action__in=("event.registration_created", "event.registration_answers_edited"),
    ).order_by("-pk").first()
    require(signup and signup.action == "event.registration_created", "operation_conflict")
    # The event lock brackets inline writes between registration creation and its audit.
    during_signup = (subject.registration.created_at, signup.created_at)
    require(_binding_audits(response, event).filter(pk__lt=signup.pk, created_at__range=during_signup).exists() or
        AuditLog.objects.filter(makerspace_id=event.makerspace_id, actor_id=subject.owner_member_id,
            action="event.stage_form.submitted", target_type=response._meta.label_lower, target_id=str(response.pk),
            meta__assignment_id=assignment.pk, pk__lt=signup.pk, created_at__range=during_signup).exists(), "operation_conflict")
