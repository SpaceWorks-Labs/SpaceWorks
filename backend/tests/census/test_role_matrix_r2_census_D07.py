"""Real staged activation, finalized evidence and source admission for D07 R2."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.utils import timezone

from tests.census.adapters.d07_factory import from_objects
from tests.census.adapters.d07_models import local_row
from tests.census.gate_guard_census_D13 import assert_no_gate_locks
from tests.census.test_objects_census_D07 import object_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]


@pytest.fixture
def construction_world(object_world):
    return from_objects(object_world.home, object_world.actor,
                        object_world.rows[object_world.home.pk], object_world.clients)


def test_prepublished_participant_gets_reviewed_catchup_with_real_response_receipt_and_audit(construction_world):
    from apps.audit.models import AuditLog
    from apps.events.models import EventCommandReceipt
    from apps.events.staged_forms.tasks import reconcile_event
    from apps.events.staged_forms.work_models import StageActivationJob

    world = construction_world
    assignment = local_row(apps.get_model("events.StageFormAssignment"), world)
    response = local_row(apps.get_model("events.StageFormResponse"), world)
    form = world.objects["stage_form"]
    job = StageActivationJob.objects.get(event=world.objects["event"], stage_form=form)
    assert (job.state, job.cursor, job.participant_ids) == ("completed", 1, [world.actor.pk])
    assert (assignment.state, assignment.owner_member_id, assignment.registration_id,
            assignment.application_id, assignment.pinned_form_revision_id) == (
        "open", world.actor.pk, world.objects["registration"].pk,
        world.objects["hackathon_application"].pk, form.current_revision_id)
    assert assignment.triggered_at < form.published_at < assignment.opens_at < assignment.effective_due_at
    assert assignment.effective_due_at == job.effective_due_at
    assert assignment.policy_snapshot["lock_on_next_stage"] is False
    assert assignment.policy_snapshot["due_mode"] == "after_trigger"
    assert (response.assignment_id, response.event_id, response.owner_member_id,
            response.form_revision_id, response.state) == (
        assignment.pk, form.event_id, world.actor.pk, form.current_revision_id, "draft")
    assert EventCommandReceipt.objects.filter(event=form.event, actor=world.actor,
                                               operation_uuid=job.operation_id).count() == 1
    query = AuditLog.objects.filter(makerspace=world.space, target_type="events.stageformassignment",
                                   target_id=str(assignment.pk), action="event.stage_form.assigned")
    assert query.count() == 1
    assert query.get().meta == {"assignment_id": assignment.pk, "stage_form_id": form.pk, "new_state": "open"}
    reconcile_event(form.event_id)
    assert form.assignments.count() == 1
    assert type(response).objects.filter(assignment=assignment).count() == 1
    assert query.count() == 1
    assert_no_gate_locks()


def test_real_writer_null_slots_do_not_hide_required_fields_or_date_constraints(construction_world):
    from tests.census.adapters.d07_workflow_rows import validate_constructed

    assignment = local_row(apps.get_model("events.StageFormAssignment"), construction_world)
    assert (assignment.extended_at, assignment.next_stage_locked_at, assignment.cancelled_at) == (None, None, None)
    validate_constructed(assignment)
    assignment.effective_due_at = assignment.opens_at
    with pytest.raises(ValidationError) as failure:
        validate_constructed(assignment)
    assert failure.value.message_dict == {"__all__": ['Constraint “stage_assignment_dates” is violated.']}
    assignment.refresh_from_db()
    assignment.triggered_at = None
    with pytest.raises(ValidationError) as failure:
        validate_constructed(assignment)
    assert set(failure.value.error_dict) == {"triggered_at"}
    assert [item.code for item in failure.value.error_dict["triggered_at"]] == ["null"]


def test_result_aggregates_are_the_finalizers_frozen_three_judge_calculation(construction_world):
    from apps.audit.models import AuditLog
    from apps.events.judging.boundary import digest
    from apps.events.judging.calculations import ALGORITHM_VERSION
    from apps.events.judging.models_scoring import JudgeAssignment, JudgeScore

    world = construction_world
    result = local_row(apps.get_model("events.EventResultRevision"), world)
    frozen = local_row(apps.get_model("events.EventResultRound"), world)
    award = local_row(apps.get_model("events.EventAward"), world)
    round_, snapshot = world.objects["judging_round"], world.objects["snapshot"]
    assert (result.version, result.algorithm_version, result.correction_of_id) == (1, ALGORITHM_VERSION, None)
    assert (round_.state, frozen.result_id, frozen.round_id) == ("finalized", result.pk, round_.pk)
    assert frozen.configuration == round_.configuration
    assert result.aggregates["rounds"] == [{"round_id": round_.pk, **frozen.calculation}]
    assert frozen.calculation["coverage_complete"] is True
    assert [row["snapshot_id"] for row in frozen.calculation["rows"]] == [snapshot.pk]
    assert [row["n"] for row in frozen.calculation["rows"]] == [3]
    assignments = JudgeAssignment.objects.filter(round=round_, submission_snapshot=snapshot)
    assert list(assignments.order_by("pk").values_list("state", flat=True)) == ["scored", "scored", "scored"]
    assert JudgeScore.objects.filter(assignment__in=assignments, submitted_at__isnull=False).count() == 3
    assert (award.result_id, award.submission_snapshot_id, award.prize_id, award.rank) == (
        result.pk, snapshot.pk, world.objects["prize"].pk, 1)
    assert result.content_sha256 == digest(result.aggregates)
    assert result.awards.count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.programme.results_finalized",
                                   target_id=str(result.pk)).count() == 1
    assert local_row(type(result), world).pk == result.pk
    from tests.census.adapters.d07_workflow_rows import validate_constructed
    result.aggregates = {}
    with pytest.raises(ValidationError) as failure:
        validate_constructed(result)
    assert set(failure.value.error_dict) == {"aggregates"}
    assert [item.code for item in failure.value.error_dict["aggregates"]] == ["blank"]
    assert_no_gate_locks()


@pytest.mark.parametrize("label", ["apiclients.ApiClient", "events.EventStaffGrantInvite",
                                  "bookings.BookingSpaceStaffGrantInvite", "makerspaces.MembershipInviteLink"])
def test_writer_owned_credentials_are_issued_once_and_release_source_gate_locks(label, construction_world):
    world = construction_world
    row = local_row(apps.get_model(label), world)
    assert row.makerspace_id == world.space.pk
    assert row.created_by_id == world.actor.pk
    assert local_row(type(row), world).pk == row.pk
    if label.endswith("Invite"):
        assert row.permissions == ["edit_details"]
        assert len(row.token_digest) == 64
    elif label.endswith("MembershipInviteLink"):
        assert (row.uses, row.max_uses, len(row.code_digest)) == (0, 1, 64)
    assert_no_gate_locks()


def test_construction_does_not_reopen_a_closed_source_gate_or_create_a_credential(construction_world):
    from apps.apiclients.models import ApiClient
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    world, now = construction_world, timezone.now()
    gate = SourceMigrationGate.objects.create(makerspace=world.space, state="quiesced", owner_id=uuid4(),
        heartbeat_at=now, lease_expires_at=now + timedelta(hours=1))
    before = ApiClient.objects.filter(makerspace=world.space).count()
    with pytest.raises(SourceMigrationGateClosed) as failure:
        local_row(ApiClient, world)
    assert failure.value.code == "tenant_migration_quiesced"
    gate.refresh_from_db()
    assert gate.state == "quiesced"
    assert ApiClient.objects.filter(makerspace=world.space).count() == before
    assert_no_gate_locks()
