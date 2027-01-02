"""Persisted claim world (wave 630, round 3): the shared reminder engine, discovery and dispatch twice.

Family contract (``operations/reminder_services.py`` docstrings and decision 627): a reminder is
due when ``remind_at <= now`` (inclusive), ``remind_at = due_at + offset`` in absolute seconds
(DST-invariant), a claim is committed once and NEVER re-claimed (at-most-once dispatch), completion
is fenced by the claim token and idempotent. Rows are seeded exactly one tick before / at / after
the lead-time boundary; every operation is run twice and must not act a second time. These worlds
need autocommit (``claim_reminders`` refuses an outer transaction), so the registry marks them
``django_db(transaction=True)``.
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError

from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE

HOUR = timedelta(hours=1)
BASE = "apps/operations/"


def _seed(space, source, ticks, now):
    """One pending reminder per tick, each due exactly ``now + tick`` with offset 0."""
    from apps.operations.reminder_services import schedule_reminders

    return [schedule_reminders(makerspace=space, source=source, subject=f"s{i}", kind="k",
                               due_at=now + tick, offsets=(0,))[0] for i, tick in enumerate(ticks)]


def schedule_case(scenario, patch):
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.reminder_services import schedule_reminders

    space, due = seed_world(scenario.now).space, scenario.now + HOUR
    arguments = dict(makerspace=space, source="census.schedule", subject="s", kind="k", due_at=due,
                     offsets=(-3600, 0))
    rows = schedule_reminders(**arguments)
    assert sorted((row.offset_seconds, row.remind_at) for row in rows) == [(-3600, scenario.now), (0, due)]
    assert [row.pk for row in schedule_reminders(**arguments)] == [row.pk for row in rows]  # second run: same identity
    assert ReminderSchedule.objects.filter(source="census.schedule").count() == 2
    moved = schedule_reminders(**{**arguments, "due_at": due + HOUR})  # a pending row moves with its due date
    assert sorted(row.remind_at for row in moved) == [due, due + HOUR]
    assert ReminderSchedule.objects.filter(source="census.schedule").count() == 2
    with pytest.raises(ValidationError):
        schedule_reminders(**{**arguments, "due_at": due.replace(tzinfo=None)})


def claim_case(scenario, patch):
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.reminder_services import claim_reminders

    now, world = scenario.now, seed_world(scenario.now)
    space = world.space
    before, at, after = _seed(space, "census.claim", (-EDGE, timedelta(), EDGE), now)
    other = _seed(space, "census.other", (-HOUR,), now)[0]
    first = claim_reminders(makerspace=space, source="census.claim", now=now)
    assert {row.pk for row in first} == {before.pk, at.pk}  # inclusive at the boundary
    assert all(row.state == "claimed" and row.claimed_at == now and row.claim_token for row in first)
    assert claim_reminders(makerspace=space, source="census.claim", now=now) == ()  # exactly once
    assert ReminderSchedule.objects.get(pk=other.pk).state == "pending"  # another source is untouched
    later = claim_reminders(makerspace=space, source="census.claim", now=now + EDGE)
    assert [row.pk for row in later] == [after.pk]
    assert claim_reminders(makerspace=space, source="census.claim", now=now + EDGE) == ()
    with pytest.raises(ValidationError):
        claim_reminders(makerspace=space, source="census.claim", now=now, limit=0)


def complete_case(scenario, patch):
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.reminder_services import claim_reminders, complete_reminder

    now, space = scenario.now, seed_world(scenario.now).space
    _seed(space, "census.complete", (-EDGE, timedelta()), now)
    done, failed = claim_reminders(makerspace=space, source="census.complete", now=now)
    arguments = dict(makerspace=space, now=now)
    assert complete_reminder(**arguments, reminder_id=done.pk, claim_token=uuid4()) is False  # wrong token
    assert ReminderSchedule.objects.get(pk=done.pk).state == "claimed"
    assert complete_reminder(**arguments, reminder_id=done.pk, claim_token=None) is False
    for _ in range(2):  # the second run is idempotent
        assert complete_reminder(**arguments, reminder_id=done.pk, claim_token=done.claim_token) is True
    row = ReminderSchedule.objects.get(pk=done.pk)
    assert (row.state, row.completed_at) == ("completed", now)
    assert complete_reminder(**arguments, reminder_id=failed.pk, claim_token=failed.claim_token, failed=True) is True
    assert ReminderSchedule.objects.get(pk=failed.pk).state == "failed"


def sweep_case(scenario, patch):
    from apps.operations import reminder_registry
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.reminder_sweeper import run_reminder_sweep
    from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject

    now, space = scenario.now, seed_world(scenario.now).space
    on_boundary, after = now + HOUR, now + HOUR + EDGE  # lead time one hour: remind_at = now / now + 1 tick
    built = []

    def discover(makerspace, at, limit, tz):
        if makerspace.pk != space.pk:
            return []
        return [ReminderSubject("on", "lead", on_boundary, (-3600,)), ReminderSubject("after", "lead", after, (-3600,))]

    def build(makerspace, row, at, tz):
        built.append(row.subject)
        return ReminderMessage(title="census", event="census.reminder")

    sent = SimpleNamespace(failed_counts=0, delivered_counts=1, scheduled=False)
    source = ReminderSource("census.sweep", "request_workflow", discover, build, None,
                            lambda makerspace, row, message, at, tz: sent, False)
    patch.setattr(reminder_registry, "REMINDER_SOURCES", (source,))
    quiet = {"dispatched": 0, "skipped": 0, "failed": 0}
    run = lambda at: run_reminder_sweep(now=at, source_keys=("census.sweep",))  # noqa: E731
    assert run(now) == {**quiet, "dispatched": 1} and built == ["on"]
    assert run(now) == quiet and built == ["on"]  # second discovery + dispatch: nothing is sent again
    assert run(now + EDGE) == {**quiet, "dispatched": 1} and built == ["on", "after"]
    assert run(now + EDGE) == quiet and built == ["on", "after"]
    states = ReminderSchedule.objects.filter(source="census.sweep").values_list("subject", "state")
    assert sorted(states) == [("after", "completed"), ("on", "completed")]


CASES = {
    BASE + "reminder_services.py::schedule_reminders": schedule_case,
    BASE + "reminder_services.py::claim_reminders": claim_case,
    BASE + "reminder_services.py::complete_reminder": complete_case,
    BASE + "reminder_sweeper.py::run_reminder_sweep": sweep_case,
}
