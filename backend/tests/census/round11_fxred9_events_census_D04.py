"""Event occurrence selection, late stage triggers and presence reminder timing."""
from datetime import time, timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def series_world(case):
    from apps.events.models import Event, EventSeries

    world, end = seed_world(case.now), case.bounds[1]
    series = EventSeries.objects.create(makerspace=world.space, title="Series", status="draft",
        recurrence_timezone="America/New_York", dtstart_local_date=case.date, dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=60)
    rows = [
        Event.objects.create(makerspace=world.space, series=series, series_occurrence_key=str(index), series_revision=series.revision,
                             title="Occurrence", status=status,
                             starts_at=at, ends_at=at + timedelta(hours=1))
        for index, (at, status) in enumerate(((end - EDGE, "published"), (end, "published"), (end + EDGE, "draft"),
                                            (end + timedelta(hours=1), "cancelled")))
    ]
    return world, series, rows


def future_occurrences(invoke, case, patch):
    _, series, rows = series_world(case)
    end = case.bounds[1]
    for at, expected in ((end - EDGE, rows[:3]), (end, rows[1:3]), (end + EDGE, rows[2:3])):
        assert set(invoke(series, at).values_list("pk", flat=True)) == {row.pk for row in expected}


def preview_series(invoke, case, patch):
    from apps.events import services_series_update as module

    world, series, rows = series_world(case)
    # Preserve real authority and future occurrence selection. Isolate the
    # recurrence engine, whose generated schedule has its own census proofs.
    patch.setattr(module, "pending_occurrences", lambda series, now: [NS(starts_at=now + timedelta(days=1))])
    end = case.bounds[1]
    for at, expected in ((end - EDGE, rows[:3]), (end, rows[1:3]), (end + EDGE, rows[2:3])):
        freeze(patch, at)
        result = invoke(series, actor=world.actor, recurrence_rule="FREQ=DAILY;COUNT=4")
        assert result == {"added_dates": [at + timedelta(days=1)], "cancelled_dates": [row.starts_at for row in expected],
                          "live_registration_count": 0}
        series.refresh_from_db()
        assert series.recurrence_rule == "FREQ=DAILY;COUNT=2"


def stage_trigger(invoke, case, patch):
    from apps.events.staged_forms.policy import StagePolicyError

    end = case.bounds[1]
    subject = NS(event=NS(starts_at=end - timedelta(days=2), ends_at=end + timedelta(days=1)))
    definition = NS(opening_mode="trigger", due_mode="absolute", opens_at=None, opening_offset_seconds=None,
                    due_at=end, due_after_seconds=None, due_event_offset_seconds=None,
                    stage="application", published_at=end - timedelta(days=1))
    on_time = invoke(definition, subject=subject, triggered_at=end - EDGE)
    assert (on_time.opens_at, on_time.due_at, on_time.adjusted_for_late_trigger) == (end - EDGE, end, False)
    for at in (end, end + EDGE):
        late = invoke(definition, subject=subject, triggered_at=at)
        assert (late.opens_at, late.due_at, late.adjusted_for_late_trigger) == (at, at + timedelta(days=1), True)
        definition.stage = "post_event"
        with pytest.raises(StagePolicyError) as refused:
            invoke(definition, subject=subject, triggered_at=at)
        assert refused.value.code == "stage_opening_not_before_due"
        definition.stage = "application"


def presence_expiry(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.presence import tasks
    from apps.presence.models import PresenceSession

    world, end = seed_world(case.now), case.bounds[1]
    reminder = Mock()
    patch.setattr(tasks, "remind", reminder)
    expires = end - timedelta(minutes=10)
    for at, expected in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        row = PresenceSession.objects.create(makerspace=world.space, account=world.actor, member=world.actor,
                                             started_at=expires - timedelta(hours=1), expires_at=expires)
        counts = {"expired": 0, "reminded": 0, "failed": 0}
        reminder.reset_mock()
        invoke(row, world.space, at, None, True, counts)
        row.refresh_from_db()
        assert (row.ended_at, row.end_reason, row.expiry_reminded_at) == (expires, "expired", at)
        assert counts == {"expired": 1, "reminded": int(expected), "failed": 0}
        assert reminder.call_count == int(expected)
        actions = AuditLog.objects.filter(makerspace=world.space, target_id=str(row.pk), action__startswith="presence.")
        assert set(actions.values_list("action", flat=True)) == {
            "presence.expired", "presence.expiry_reminded" if expected else "presence.expiry_reminder_skipped",
        }


def bulk_invites(invoke, case, patch):
    from apps.events.invites import create_invite
    from apps.events.models import Event, EventInvite

    world, end = seed_world(case.now), case.bounds[1]
    event = Event.objects.create(makerspace=world.space, title="Invitations", starts_at=end + timedelta(days=1),
                                 ends_at=end + timedelta(days=2), status="published")
    for index, (at, added) in enumerate(((end - EDGE, 0), (end, 1), (end + EDGE, 1))):
        address = f"proof-{index}@example.test"
        freeze(patch, end - timedelta(hours=1))
        prior, _ = create_invite(event, actor=world.actor, email=address, expires_at=end)
        freeze(patch, at)
        assert invoke(event, world.actor, [address], expires_at=end + timedelta(days=1), send_email=False) == added
        rows = EventInvite.objects.filter(event=event, email_digest=prior.email_digest)
        assert list(rows.order_by("pk").values_list("expires_at", flat=True)) == (
            [end, end + timedelta(days=1)] if added else [end])


def calendar_shifts(invoke, case, patch):
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.contributions.models_shifts import EventShift, EventShiftSignup
    from tests.census.round11_r17_world_census_D04 import help_world

    world, end = help_world(case, patch), case.bounds[1]
    shift = EventShift.objects.get(event=world.event, kind="volunteer")
    member = world.users[0]
    role = EventRoleAssignment.objects.get(event=world.event, member=member, role="volunteer")
    stop = end - timedelta(days=90)
    EventShift.objects.filter(pk=shift.pk).update(starts_at=stop - timedelta(hours=1), ends_at=stop,
                                                signup_deadline=stop - timedelta(hours=2))
    signup = EventShiftSignup.objects.create(event=world.event, makerspace=world.space, shift=shift,
                                            assignment=role, member=member, state="approved")
    for at, expected in ((end - EDGE, [signup.pk]), (end, [signup.pk]), (end + EDGE, [])):
        freeze(patch, at)
        assert list(invoke(world.space, member).values_list("pk", flat=True)) == expected
        assert not invoke(world.space, world.users[1]).exists()


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("events.services_series_update", "_future_occurrences", future_occurrences),
        ("events.services_series_update", "preview_series", preview_series),
        ("events.staged_forms.trigger_service", "schedule", stage_trigger),
        ("presence.tasks", "_expire_row", presence_expiry),
        ("events.services_bulk_invites", "bulk_invites", bulk_invites),
        ("events.calendar_feed_shifts", "shift_signups", calendar_shifts),
    )
}
DATABASE_CASES = set(CASES) - {key("events.staged_forms.trigger_service", "schedule")}
