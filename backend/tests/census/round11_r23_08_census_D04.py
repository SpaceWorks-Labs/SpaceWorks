"""Round 23 shard 08 (decisions 627, 760): staged-forms activation and rescheduling on ``round11_r23_world_stage.stage_world`` (New York space, real definitions + assignments).

* ``stage_workflow.activate_locked``      the new assignment is ``scheduled`` while ``opens_at > now``, ``open`` from the opening instant to ``due`` (exclusive), ``overdue`` from ``due``;
                                          a catch-up activation needs ``due_at > now`` strictly (``stage_deadline_requires_review`` at the instant)
* ``assignment_workflow.reactivate_imported_locked`` a paused imported assignment reopens only for a deadline strictly after ``now``; it opens AT ``now`` with the new deadline
* ``lifecycle.reschedule_event_locked``   an event-relative assignment follows a moved event by its ELAPSED second offsets (no calendar shift across a clock change)
* ``stage_workflow.validate_definition``  an opening equal to the deadline is refused (``stage_opening_not_before_due``); one microsecond earlier is valid
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_r23_world_stage_census_D04 import DAY, EDGE, assign, freeze, outer, probes, stage_world
from tests.census.scenarios_census_D04 import key

_S = "events.staged_forms."


def _definition(w, **values):
    from tests.events.staged_forms.conftest import definition
    return definition(w.env, key="d" + uuid4().hex[:10], due_after_seconds=None, **values)


def activate(scenario, patch):
    from apps.events.staged_forms.stage_workflow import activate_locked
    from apps.payments.event_payouts.errors import PayoutError
    w = stage_world(scenario, patch)
    with outer(w) as (event, locks):
        for opens, due, expected in ((w.end, w.end + DAY, ("scheduled", "open", "open")), (w.end - DAY, w.end, ("open", "overdue", "overdue"))):
            for at, state in zip(probes(scenario)[1], expected, strict=True):
                row = _definition(w, opening_mode="absolute", opens_at=opens, due_mode="absolute", due_at=due)
                freeze(patch, at)
                assignment = activate_locked(definition=row, subject=w.subject, locks=locks)
                assert (assignment.opens_at, assignment.effective_due_at, assignment.state) == (opens, due, state), (scenario.name, at, assignment.state)
        for at, refused in zip(probes(scenario)[1], (False, True, True), strict=True):
            row = _definition(w, opening_mode="absolute", opens_at=w.end - 30 * DAY, due_mode="absolute", due_at=w.end + 30 * DAY)
            freeze(patch, at)
            try:
                assignment = activate_locked(definition=row, subject=w.subject, locks=locks, due_at=w.end)
                got = False
            except PayoutError as error:
                assert error.detail["code"] == "stage_deadline_requires_review", (scenario.name, at, error.detail)
                got = True
            assert got is refused, (scenario.name, at)
            if not got:
                assert (assignment.opens_at, assignment.effective_due_at, assignment.state) == (at, w.end, "open"), (scenario.name, at)


def reactivate(scenario, patch):
    from apps.events.staged_forms.assignment_workflow import reactivate_imported_locked
    from apps.events.staged_forms.response_models import StageFormAssignment
    from apps.payments.event_payouts.errors import PayoutError
    w = stage_world(scenario, patch)
    with outer(w) as (event, locks):
        for at, refused in zip(probes(scenario)[1], (False, True, True), strict=True):
            row = assign(w, locks, w.end - 2 * DAY, w.end - DAY, state="overdue")
            StageFormAssignment.objects.filter(pk=row.pk).update(imported_paused=True)
            row.refresh_from_db()
            freeze(patch, at)
            try:
                got = reactivate_imported_locked(row, due_at=w.end, actor=w.manager)
                blocked = False
            except PayoutError as error:
                assert error.detail["code"] == "invalid_stage_deadline", (scenario.name, at, error.detail)
                blocked = True
            assert blocked is refused, (scenario.name, at)
            if not blocked:
                assert (got.imported_paused, got.opens_at, got.effective_due_at, got.state) == (False, at, w.end, "open"), (scenario.name, at)


def reschedule(scenario, patch):
    from apps.events.staged_forms.lifecycle import reschedule_event_locked
    w = stage_world(scenario, patch)
    with outer(w) as (event, locks):
        row = _definition(w, opening_mode="event_start", opening_offset_seconds=-86400, due_mode="event_start", due_event_offset_seconds=86400)
        from apps.events.staged_forms.stage_workflow import activate_locked
        first = activate_locked(definition=row, subject=w.subject, locks=locks)
        assert (first.opens_at, first.effective_due_at) == (event.starts_at - timedelta(seconds=86400), event.starts_at + timedelta(seconds=86400)), scenario.name
        moved = timedelta(days=2, hours=1)
        event.starts_at += moved
        event.ends_at += moved
        event.event_date_revision += 1
        event.save()
        reschedule_event_locked(event=event, locks=locks, actor=w.manager)
        first.refresh_from_db()
        assert first.opens_at == event.starts_at - timedelta(seconds=86400), (scenario.name, first.opens_at)
        assert first.effective_due_at == event.starts_at + timedelta(seconds=86400), (scenario.name, first.effective_due_at)
        assert first.due_revision == 2, scenario.name


def validate(scenario, patch):
    from apps.events.staged_forms.policy import StagePolicyError
    from apps.events.staged_forms.stage_workflow import validate_definition
    w = stage_world(scenario, patch)
    for delta, refused in ((timedelta(0), True), (EDGE, False)):
        row = _definition(w, opening_mode="absolute", opens_at=w.end, due_mode="absolute", due_at=w.end + delta)
        try:
            validate_definition(row, w.event, w.manager)
            got = False
        except StagePolicyError as error:
            assert "stage_opening_not_before_due" in str(error.args) + str(getattr(error, "code", "")), (scenario.name, delta, error)
            got = True
        assert got is refused, (scenario.name, delta)


CASES = {
    key(_S + "stage_workflow", "activate_locked"): activate,
    key(_S + "assignment_workflow", "reactivate_imported_locked"): reactivate,
    key(_S + "lifecycle", "reschedule_event_locked"): reschedule,
    key(_S + "stage_workflow", "validate_definition"): validate,
}
DATABASE_CASES = set(CASES)
