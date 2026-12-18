"""Review-stage and mentor-round matrices over live model choices and real services."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.hackathons import admission_stages as stages
from apps.events.hackathons.admission_errors import ProgrammeError as AdmissionError
from apps.events.contributions.errors import ProgrammeError
from apps.events.mentoring import round_workflow as mentoring
from apps.events.mentoring.models_rounds import MentorRound
from apps.events.models_commands import EventCommandReceipt
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.census.event_support_census_D10 import (
    assert_audit, assert_other_models_unchanged, assert_receipt, command, world,
)
from tests.census.generated_events_census_D10 import FAMILIES, parameters
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STAGE, MENTOR, _CREW = FAMILIES
STAGE_MOVES = {"draft": {"open"}, "open": {"closed"}, "closed": {"open"}}
MENTOR_MOVES = {"open": ({"draft"}, "live"), "close": ({"draft", "live"}, "closed"),
                "skip": ({"draft", "live"}, "skipped")}


def test_live_round_choices_and_state_tables_have_an_independent_reviewed_policy():
    assert tuple(value for value, _ in STAGE.model._meta.get_field("state").flatchoices) == STAGE.states
    assert tuple(value for value, _ in MENTOR.model._meta.get_field("state").flatchoices) == MENTOR.states
    assert stages.MOVES == STAGE_MOVES
    assert STAGE.commands == (*STAGE.states, "__invalid__")
    assert MENTOR.commands == (*MENTOR_MOVES, "__invalid__")


def stage_at(w, state):
    row = w.stage
    assert (row.state, row.version, row.created_by_id) == ("draft", 1, w.actor.pk)
    for target in ({"draft": (), "open": ("open",), "closed": ("open", "closed")}[state]):
        row = stages.update(event_id=w.event.pk, stage_id=row.pk, actor=w.actor,
                            data=command(row.version, state=target))
    assert row.state == state
    return row


@pytest.mark.parametrize("source,target", parameters(STAGE))
def test_admission_stage_from_every_live_pair(source, target):
    w = world()
    row = stage_at(w, source)
    version = row.version
    old = STAGE.model.objects.filter(pk=row.pk).values().get()
    operation = command(version, state=target)
    before, audits, receipts = snapshot(), AuditLog.objects.count(), EventCommandReceipt.objects.count()
    def invoke(data):
        return stages.update(event_id=w.event.pk, stage_id=row.pk, actor=w.actor, data=data)
    if target != source and target not in STAGE_MOVES[source]:
        with pytest.raises(AdmissionError) as failure:
            invoke(operation)
        assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
        assert failure.value.detail == {"code": "invalid_transition", "detail": "This stage cannot move to that state.", "fields": {}}
        assert snapshot() == before
        return
    result = invoke(operation)
    saved = STAGE.model.objects.filter(pk=row.pk).values().get()
    assert (result.pk, result.state, result.version) == (row.pk, target, version + 1)
    assert saved == {**old, "state": target, "version": version + 1}
    assert_audit(audits, w, result, "event.admission_stage.updated", {
        "event_id": w.event.pk, "stage_id": row.pk, "position": row.position,
        "changed": [] if source == target else ["state"], "state": target})
    assert_receipt(w, operation, result, receipts, admission=True)
    assert_other_models_unchanged(before, result._meta.label, "audit.AuditLog", "events.EventCommandReceipt")
    after = snapshot()
    assert invoke(operation).pk == row.pk
    assert snapshot() == after
    with pytest.raises(AdmissionError) as stale:
        invoke(command(version, state=target))
    assert response_pair(workflow_exception_handler(stale.value, {})) == (409, "stale_version")
    assert stale.value.detail == {"code": "stale_version", "detail": "This item changed. Refresh and review it.",
                                 "fields": {}, "current_version": version + 1}
    assert snapshot() == after


def mentor_at(w, state):
    now = timezone.now()
    row = MentorRound.objects.create(event=w.event, makerspace=w.space, index=1, key="d10", label="D10",
                                    opens_at=now - timedelta(hours=1), closes_at=now + timedelta(hours=1))
    if state != "draft":
        row = mentoring.transition(actor=w.actor, event_id=w.event.pk, round_id=row.pk,
            payload=command(row.version), action={"live": "open", "closed": "close", "skipped": "skip"}[state]).row
    assert row.state == state
    return row


@pytest.mark.parametrize("source,action", parameters(MENTOR))
def test_mentor_round_from_every_live_state_and_command(source, action):
    w = world()
    row = mentor_at(w, source)
    old = MentorRound.objects.filter(pk=row.pk).values().get()
    operation = command(row.version)
    before, audits, receipts = snapshot(), AuditLog.objects.count(), EventCommandReceipt.objects.count()
    def invoke(data):
        return mentoring.transition(actor=w.actor, event_id=w.event.pk, round_id=row.pk, payload=data, action=action)
    allowed, destination = MENTOR_MOVES.get(action, (set(), None))
    if source not in allowed:
        with pytest.raises(ProgrammeError) as failure:
            invoke(operation)
        status = 400 if action == "__invalid__" and source in {"draft", "live"} else 409
        detail = "Unknown round command." if status == 400 else "This action is unavailable in the current state."
        assert response_pair(workflow_exception_handler(failure.value, {})) == (status, "invalid_transition")
        assert failure.value.detail == {"code": "invalid_transition", "detail": detail, "fields": {}}
        assert snapshot() == before
        return
    result = invoke(operation)
    saved = MentorRound.objects.filter(pk=row.pk).values().get()
    assert (result.status, result.replayed, result.row.pk) == (200, False, row.pk)
    assert saved == {**old, "state": destination, "version": row.version + 1}
    assert_audit(audits, w, result.row, "event.programme.round." + action,
                 {"event_id": w.event.pk, "version": row.version + 1})
    assert_receipt(w, operation, result.row, receipts, admission=False)
    assert_other_models_unchanged(before, row._meta.label, "audit.AuditLog", "events.EventCommandReceipt")
    after = snapshot()
    replay = invoke(operation)
    assert (replay.status, replay.replayed, replay.row.pk) == (200, True, row.pk)
    assert snapshot() == after
    with pytest.raises(ProgrammeError) as stale:
        invoke(command(row.version))
    assert response_pair(workflow_exception_handler(stale.value, {})) == (409, "stale_version")
    assert stale.value.detail == {"code": "stale_version", "detail": "This item changed.",
                                 "fields": {}, "current_version": row.version + 1}
    assert snapshot() == after
