"""A2 assignment/score/rank/reason/score-next and pairwise HTTP effects."""
import pytest

from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
from tests.modules.switch_matrix_object_helpers import response_pair

from tests.events.judging_world_cx11a_a2 import assignment, extra_snapshot, judge_role, open_round
from tests.events.route_helpers_cx11a_a2 import (
    admission_alternative, audits, command, cycle, judging_switches, missing_event, model, send, staff_world,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
@pytest.mark.parametrize("operation", ["detail", "score", "rank", "recuse", "skip", "next-project"])
def test_assignment_commands_retain_real_judgment_and_refuse_replay_off(operation, key, native):
    space, client, foreign, rows = staff_world(native)
    original_features = list(space.enabled_features)
    admission_alternative(space, key)
    judge = judge_role(rows)
    round_ = open_round(rows, "top3" if operation == "rank" else "weighted_1_5")
    actor, snapshot = rows["role"].member, rows["snapshot"]
    assigned = None if operation == "next-project" else assignment(rows, round_, judge)
    kwargs = {"pk": rows["event"].pk}
    body, method = command(), "post"
    route = "admin-judge-assignments-" + operation
    action = {"score": "score_submitted", "rank": "ranking_submitted", "recuse": "judge_recuse",
              "skip": "judge_skip", "next-project": "judge_pulled_project"}.get(operation)
    if operation == "next-project":
        route, body = "admin-judging-rounds-next-project", command(0)
        kwargs["round_id"] = round_.pk
    else:
        kwargs["assignment_id"] = assigned.pk
    if operation == "detail":
        method, body = "get", {}
    elif operation == "score":
        body.update(scores={"quality": 4}, notes="Private A2 judgment", team_feedback="A2 helpful feedback")
    elif operation == "rank":
        body["ordered_top3"] = [snapshot.pk]
    elif operation in ("recuse", "skip"):
        body["reason"] = "A2 declared reason"

    def inspect(response):
        if operation == "detail":
            assert (response.data["id"], response.data["snapshot_id"], response.data["scores"]) == (
                assigned.pk, snapshot.pk, {})
            return
        saved = model("JudgeAssignment").objects.get(round=round_, judge_role_assignment=judge,
            submission_snapshot=snapshot)
        assert (saved.version, saved.state) == ((1, "assigned") if operation == "next-project" else
            (2, {"score": "scored", "rank": "scored", "recuse": "recused", "skip": "skipped"}[operation]))
        assert audits(space, actor, "event.programme." + action).count() == 1
        assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=actor,
            operation_uuid=body["operation_id"]).count() == 1
        if operation == "score":
            score = model("JudgeScore").objects.get(assignment=saved)
            assert (score.criterion_values, score.notes, score.team_feedback) == (
                {"quality": 4}, "Private A2 judgment", "A2 helpful feedback")
            assert score.submitted_at is not None
        elif operation == "rank":
            ballot = model("JudgeRankingBallot").objects.get(round=round_, judge=judge)
            assert list(ballot.choices.values_list("assignment_id", "rank")) == [(saved.pk, 1)]
        elif operation in ("recuse", "skip"):
            assert (saved.reason.actor_id, saved.reason.body) == (actor.pk, "A2 declared reason")
        else:
            assert (response.data["assignment_id"], response.data["snapshot_id"]) == (saved.pk, snapshot.pk)

    if key == "events.applications":
        # Applications-only mode has no submission/judge authority (C-32, 524).
        before = domain_snapshot()
        with no_domain_writes():
            refused = send(client, route, kwargs, body, method)
        assert response_pair(refused) == (404, "not_found")
        assert domain_snapshot() == before
        restore(space, "enabled_features", original_features)
        disable(space, "events.applications")
    effective_key = "events.hackathons" if key == "events.applications" else key
    cycle(space, client, foreign, route, kwargs, body, inspect, method=method,
          switches=judging_switches(effective_key), missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.pairwise_judging"])
@pytest.mark.parametrize("operation", ["state", "next", "compare", "skip", "recuse"])
def test_pairwise_commands_keep_cursor_and_comparison_across_independent_gates(operation, key, native):
    space, client, foreign, rows = staff_world(native)
    admission_alternative(space, key)
    judge, actor = judge_role(rows), rows["role"].member
    round_ = open_round(rows, "pairwise")
    second = extra_snapshot(rows)
    model("JudgingRoundProject").objects.create(round=round_, snapshot=second)
    previous = assignment(rows, round_, judge, state="scored")
    current = assignment(rows, round_, judge, second)
    cursor = model("JudgePairwiseCursor").objects.create(event=rows["event"], round=round_,
        judge=judge, previous=None if operation == "next" else previous, current=current)
    kwargs = {"pk": rows["event"].pk, "round_id": round_.pk}
    body = command(cursor.version)
    method = "get" if operation == "state" else "post"
    if operation == "compare":
        body.update(outcome="current", notes="A2 comparison")
    elif operation == "skip":
        body["notes"] = "A2 skip"
    elif operation == "recuse":
        body["reason"] = "A2 conflict"

    def inspect(response):
        cursor.refresh_from_db()
        current.refresh_from_db()
        if operation == "state":
            assert response.data["round_id"] == round_.pk
            assert cursor.version == 1
            return
        assert cursor.version == 2
        assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=actor,
            operation_uuid=body["operation_id"]).count() == 1
        expected = {"next": "scored", "compare": "scored", "skip": "skipped", "recuse": "recused"}[operation]
        assert current.state == expected
        if operation in ("compare", "skip"):
            assert list(model("JudgePairwiseComparison").objects.filter(round=round_).values_list(
                "previous_id", "current_id", "outcome")) == [(previous.pk, current.pk,
                    "current" if operation == "compare" else "skip")]
        action = {"next": "pairwise_project_shown", "compare": "pairwise_compared",
                  "skip": "pairwise_skipped", "recuse": "judge_recuse"}[operation]
        assert audits(space, actor, "event.programme." + action).count() == 1

    cycle(space, client, foreign, "admin-pairwise-" + operation, kwargs, body, inspect,
          method=method, switches=judging_switches(key), missing_kwargs=missing_event(kwargs))
