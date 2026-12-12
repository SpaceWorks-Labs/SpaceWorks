"""EVT-GAP-C: round definitions, judge commands and pairwise judging by event state (decisions 1172, 1187).

Live proofs: `test_judge_commands_cx11a_a2.py`. Round definitions go through `judging.boundary.mutation`
(`manage_hackathon`, never `Event.status`). Judge commands need the judge permission, which a role-derived grant gives
(`contributions/authority.py`): per decision 1187 it survives the end of the event until results are published and lapses on
cancel, where the same body is refused 404 `not_found` (concealed) and nothing is written.
"""
import pytest

from tests.events.judging_world_cx11a_a2 import assignment, extra_snapshot, judge_role, open_round
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "completed", "cancelled"]


def _set(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", STATES)
def test_round_create_and_edit_apply_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event, round_ = rows["event"], rows["round"]
    _set(event, status)
    created = send(client, "admin-judging-rounds-list", {"pk": event.pk}, command(0, key="evtgc-round", mode="top3"))
    assert response_pair(created) == (201, None), created.data
    new = model("JudgingRound").objects.get(event=event, key="evtgc-round")
    assert (new.mode, new.state, new.version) == ("top3", "draft", 1)
    edited = send(client, "admin-judging-rounds-detail", {"pk": event.pk, "round_id": round_.pk},
                  command(round_.version, min_reviews=4), "patch")
    assert response_pair(edited) == (200, None), edited.data
    round_.refresh_from_db()
    assert (round_.min_reviews, round_.version) == (4, 2)


def _refused_or_applied(status, response, space, rows, action, apply_check):
    if status == "cancelled":
        assert response_pair(response) == (404, "not_found"), response.data
        assert audits(space, rows["role"].member, "event.programme." + action).count() == 0
    else:
        assert response_pair(response) == (200, None), response.data
        apply_check()
        assert audits(space, rows["role"].member, "event.programme." + action).count() == 1


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("operation", ["score", "rank", "recuse", "skip"])
def test_assignment_commands_follow_judge_authority_by_event_state(operation, status):
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    round_ = open_round(rows, "top3" if operation == "rank" else "weighted_1_5")
    assigned = assignment(rows, round_, judge)
    body = command()
    if operation == "score":
        body.update(scores={"quality": 4}, notes="EVTGC judgment", team_feedback="EVTGC feedback")
    elif operation == "rank":
        body["ordered_top3"] = [rows["snapshot"].pk]
    else:
        body["reason"] = "EVTGC declared reason"
    _set(rows["event"], status)
    response = send(client, "admin-judge-assignments-" + operation,
                    {"pk": rows["event"].pk, "assignment_id": assigned.pk}, body)
    action = {"score": "score_submitted", "rank": "ranking_submitted", "recuse": "judge_recuse", "skip": "judge_skip"}[operation]
    expected = {"score": "scored", "rank": "scored", "recuse": "recused", "skip": "skipped"}[operation]

    def check():
        assigned.refresh_from_db()
        assert (assigned.version, assigned.state) == (2, expected)

    _refused_or_applied(status, response, space, rows, action, check)
    if status == "cancelled":
        assigned.refresh_from_db()
        assert (assigned.version, assigned.state) == (1, "assigned")


@pytest.mark.parametrize("status", STATES)
def test_next_project_pull_follows_judge_authority_by_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    round_ = open_round(rows, "weighted_1_5")
    _set(rows["event"], status)
    response = send(client, "admin-judging-rounds-next-project", {"pk": rows["event"].pk, "round_id": round_.pk}, command(0))

    def check():
        saved = model("JudgeAssignment").objects.get(round=round_, judge_role_assignment=judge)
        assert (saved.version, saved.state, saved.submission_snapshot_id) == (1, "assigned", rows["snapshot"].pk)

    _refused_or_applied(status, response, space, rows, "judge_pulled_project", check)
    if status == "cancelled":
        assert not model("JudgeAssignment").objects.filter(round=round_).exists()


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("operation", ["next", "compare", "skip", "recuse"])
def test_pairwise_commands_follow_judge_authority_by_event_state(operation, status):
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    round_ = open_round(rows, "pairwise")
    second = extra_snapshot(rows)
    model("JudgingRoundProject").objects.create(round=round_, snapshot=second)
    previous = assignment(rows, round_, judge, state="scored")
    current = assignment(rows, round_, judge, second)
    cursor = model("JudgePairwiseCursor").objects.create(event=rows["event"], round=round_, judge=judge,
        previous=None if operation == "next" else previous, current=current)
    body = command(cursor.version)
    if operation == "compare":
        body.update(outcome="current", notes="EVTGC comparison")
    elif operation == "skip":
        body["notes"] = "EVTGC skip"
    elif operation == "recuse":
        body["reason"] = "EVTGC conflict"
    _set(rows["event"], status)
    response = send(client, "admin-pairwise-" + operation, {"pk": rows["event"].pk, "round_id": round_.pk}, body)
    action = {"next": "pairwise_project_shown", "compare": "pairwise_compared",
              "skip": "pairwise_skipped", "recuse": "judge_recuse"}[operation]
    expected = {"next": "scored", "compare": "scored", "skip": "skipped", "recuse": "recused"}[operation]

    def check():
        cursor.refresh_from_db()
        current.refresh_from_db()
        assert (cursor.version, current.state) == (2, expected)

    _refused_or_applied(status, response, space, rows, action, check)
    if status == "cancelled":
        cursor.refresh_from_db()
        assert cursor.version == 1


def test_finalists_apply_still_advances_the_scored_projects_on_a_completed_event():
    """Decision 1187: judge authority survives a completed event until results are published, so the reviewed scores
    still count and apply advances the finalist exactly as on a live event."""
    from tests.events.test_closed_event_judging_evtgc import _finalist_world
    space, client, rows, params = _finalist_world()
    pk = rows["event"].pk
    _set(rows["event"], "completed")
    preview = send(client, "admin-finalists-preview", {"pk": pk}, params, "get")
    assert response_pair(preview) == (200, None), preview.data
    assert [f["snapshot_id"] for f in preview.data["finalists"]] == [rows["snapshot"].pk]
    applied = send(client, "admin-finalists-apply", {"pk": pk}, command(fingerprint=preview.data["fingerprint"], **params))
    assert response_pair(applied) == (200, None), applied.data
    assert model("FinalistAdvance").objects.filter(event=rows["event"]).count() == 1
