"""Round 23 shard 02 (decisions 627, 760): staged-forms assignment clock on ``round11_r23_world_stage.stage_world`` (New York space, real ``activate_locked`` rows).

* ``stage_workflow.reconcile_deadlines_locked``  an assignment goes overdue (and its response locks) when ``now >= effective_due_at``; a scheduled one opens when ``opens_at <= now``
* ``lifecycle.reconcile_participant_locked``     ``lock_on_next_stage`` fires once ``now >= event.starts_at`` (rank 4 after a rank-3 stage), never before
* ``guards.readiness``                           a required stage that has not opened (``opens_at > now``) does not block; from ``opens_at`` it does
* ``upload_commands.editable``                   a response is editable while ``opens_at <= now < effective_due_at``
* ``projections.assignment_summary``             an open assignment projects as ``overdue`` from the due instant
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_stage_census_D04 import DAY, EDGE, assign, freeze, outer, probes, stage_world
from tests.census.scenarios_census_D04 import key

_S = "events.staged_forms."


def reconcile_deadlines(invoke, case, patch):
    from apps.events.staged_forms.response_models import StageFormResponse
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        for at, late in zip(probes(case)[1], (False, True, True), strict=True):
            closing = assign(w, locks, w.end - DAY, w.end)
            opening = assign(w, locks, w.end, w.end + DAY, state="scheduled")
            invoke(event=event, now=at, locks=locks)
            closing.refresh_from_db(), opening.refresh_from_db()
            response = StageFormResponse.objects.get(assignment=closing)
            assert (closing.state, response.state) == (("overdue", "locked") if late else ("open", "draft")), (case.name, at, closing.state)
            assert response.locked_at == (at if late else None), (case.name, at)
            assert opening.state == ("open" if at >= w.end else "scheduled"), (case.name, at, opening.state)


def reconcile_participant(invoke, case, patch):
    from apps.events.staged_forms.response_models import StageFormAssignment
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        for at, locked in zip(probes(case)[1], (False, True, True), strict=True):
            row = assign(w, locks, w.end - DAY, w.end + 5 * DAY)
            StageFormAssignment.objects.filter(pk=row.pk).update(policy_snapshot={**row.policy_snapshot, "stage": "accepted_rsvp",
                "activation_point": "rsvp", "lock_on_next_stage": True, "lock_suppressed_through_rank": -1})
            invoke(subject=w.subject, locks=locks, now=at)
            row.refresh_from_db()
            assert row.next_stage_locked_at == (at if locked else None), (case.name, at, row.next_stage_locked_at)


def readiness(invoke, case, patch):
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        assign(w, locks, w.end, w.end + DAY, state="scheduled", required=True, missed_action="block", blocked_actions=["claim_submit"])
        for at, ready in zip(probes(case)[1], (True, False, False), strict=True):
            result = invoke(w.subject, "claim_submit", now=at)
            assert result["ready"] is ready, (case.name, at, result)


def editable(invoke, case, patch):
    from apps.payments.event_payouts.errors import PayoutError
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        row = assign(w, locks, w.end - DAY, w.end)
        for at, closed in zip(probes(case)[1], (False, True, True), strict=True):
            try:
                got = invoke(row, actor=w.owner, now=at)
                refused = False
            except PayoutError as error:
                assert error.detail["code"] == "stage_response_closed", (case.name, at, error.detail)
                refused = True
            assert refused is closed, (case.name, at)
            if not refused:
                assert got.assignment_id == row.pk
        early = assign(w, locks, w.end, w.end + DAY, state="scheduled")
        try:
            invoke(early, actor=w.owner, now=w.end - EDGE)
            raise AssertionError("an assignment that has not opened must refuse")
        except PayoutError as error:
            assert error.detail["code"] == "stage_response_closed", (case.name, error.detail)
        assert invoke(early, actor=w.owner, now=w.end).assignment_id == early.pk


def summary(invoke, case, patch):
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        row = assign(w, locks, w.end - DAY, w.end)
        for at, state in zip(probes(case)[1], ("open", "overdue", "overdue"), strict=True):
            freeze(patch, at)
            assert invoke(row)["state"] == state, (case.name, at)


def _case(module, name, exercise):
    operation = key(_S + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict((
    _case("stage_workflow", "reconcile_deadlines_locked", reconcile_deadlines),
    _case("lifecycle", "reconcile_participant_locked", reconcile_participant),
    _case("guards", "readiness", readiness),
    _case("upload_commands", "editable", editable),
    _case("projections", "assignment_summary", summary),
))
DATABASE_CASES = set(CASES)
