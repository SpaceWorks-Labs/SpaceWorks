"""FIX-W7-EVT (decision 1187): role-derived judge authority survives the event's end.

It lapses only when the event is cancelled or not published (draft) or once results are published, and it grants
nothing outside judging. Before the fix `contributions/authority.live` dropped every role source once
`event.ends_at` passed, so judges could not be assigned or scored and `finalists-apply` saw no scores.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.contributions.authority import active_entitlements
from tests.accounts.account_factories import make_staff
from tests.events.judging_world_cx11a_a2 import announced_result, assignment, judge_role, open_round
from tests.events.route_helpers_cx11a_a2 import command, model, send, staff_world
from tests.events.test_closed_event_judging_evtgc import _finalist_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def end(event):
    event.starts_at = timezone.now() - timedelta(hours=5)
    event.ends_at = timezone.now() - timedelta(hours=1)
    event.save(update_fields=["starts_at", "ends_at"])


def _score(client, rows, assigned):
    body = command(assigned.version, scores={"quality": 4}, notes="fw7e", team_feedback="fw7e feedback")
    return send(client, "admin-judge-assignments-score",
                {"pk": rows["event"].pk, "assignment_id": assigned.pk}, body)


def test_role_judge_is_assigned_and_scores_on_an_ended_event():
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    round_ = open_round(rows)
    end(rows["event"])
    assert active_entitlements(event_id=rows["event"].pk).filter(role_assignment=judge).count() == 1
    plan = command(round_.version, judge_role_assignment_ids=[judge.pk], dry_run=True, seed="fw7e")
    planned = send(client, "admin-judging-rounds-assign", {"pk": rows["event"].pk, "round_id": round_.pk}, plan)
    assert response_pair(planned) == (200, None), planned.data
    assigned = assignment(rows, round_, judge)
    scored = _score(client, rows, assigned)
    assert response_pair(scored) == (200, None), scored.data
    assert model("JudgeScore").objects.filter(assignment=assigned, criterion_values={"quality": 4}).count() == 1


def test_finalists_apply_counts_the_scores_of_a_role_judge_on_an_ended_event():
    space, client, rows, params = _finalist_world()
    end(rows["event"])
    pk = rows["event"].pk
    preview = send(client, "admin-finalists-preview", {"pk": pk}, params, "get")
    assert response_pair(preview) == (200, None), preview.data
    assert [f["snapshot_id"] for f in preview.data["finalists"]] == [rows["snapshot"].pk]
    applied = send(client, "admin-finalists-apply", {"pk": pk}, command(fingerprint=preview.data["fingerprint"], **params))
    assert response_pair(applied) == (200, None), applied.data
    assert model("FinalistAdvance").objects.filter(event=rows["event"]).count() == 1


def test_judge_writes_are_refused_once_results_are_published():
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    round_ = open_round(rows)
    assigned = assignment(rows, round_, judge)
    end(rows["event"])
    announced_result(rows)
    assert active_entitlements(event_id=rows["event"].pk).filter(role_assignment=judge).count() == 0
    refused = _score(client, rows, assigned)
    assert response_pair(refused) == (404, "not_found"), refused.data
    assert not model("JudgeScore").objects.filter(assignment=assigned).exists()


@pytest.mark.parametrize("status", ["cancelled", "draft"])
def test_role_judge_authority_lapses_on_a_cancelled_or_unpublished_event(status):
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    round_ = open_round(rows)
    assigned = assignment(rows, round_, judge)
    end(rows["event"])
    rows["event"].status = status
    rows["event"].save(update_fields=["status"])
    assert active_entitlements(event_id=rows["event"].pk).filter(role_assignment=judge).count() == 0
    refused = _score(client, rows, assigned)
    assert response_pair(refused) == (404, "not_found"), refused.data


def test_ended_event_still_drops_non_judge_role_authority():
    """Control: the carve-out is judge-only; a mentor role source still lapses when the event ends."""
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    actor = make_staff(space, username="fw7e-mentor", access_status="active")
    role = model("EventRoleAssignment").objects.create(event=event, makerspace=space, member=actor,
        role="mentor", state="approved", approved_by=rows["role"].member)
    grant = model("EventStaffGrant").objects.create(event=event, makerspace=space, user=actor,
        granted_by=rows["role"].member, permissions=["mentor_queue"])
    model("EventGrantEntitlement").objects.create(event=event, makerspace=space, grant=grant,
        source_kind="role", role_assignment=role, permissions=["mentor_queue"], created_by=rows["role"].member)
    live = active_entitlements(event_id=event.pk).filter(role_assignment=role)
    assert live.count() == 1
    end(event)
    assert active_entitlements(event_id=event.pk).filter(role_assignment=role).count() == 0
