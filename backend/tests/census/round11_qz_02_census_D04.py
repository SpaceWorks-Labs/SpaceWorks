"""Round 11 lane qz (decision 759): space_controls announcements, reminders and the scheduled archive/purge.

Contract: a platform announcement is live from ``starts_at`` INCLUSIVE to ``ends_at`` EXCLUSIVE and a scheduled
step is due at ``archive_on``/``purge_due_at`` INCLUSIVE; all of these are absolute instants, so the boundary is
one microsecond around the stored instant and never a local day. The one place a wall-clock day is rendered
(``schedule_mail._day``) must show the SPACE's own zone (decision 627 rule 2), with the abbreviation and the
midnight literal written out per scenario.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
# (zone abbreviation at local midnight starting the day, at 23:30 on it, at the next midnight)
ZONES = {"spring": ("EST", "EDT", "EDT"), "fall": ("EDT", "EST", "EST")}


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def row(**values):
    return NS(**{"cancelled_at": None, "ends_at": None, **values})


def announcement_status(case, invoke, patch):
    start, end = case.bounds
    for at, expected in ((start - EDGE, "scheduled"), (start, "live"), (end - EDGE, "live"), (end, "ended"),
                         (end + EDGE, "ended")):
        assert invoke(row(starts_at=start, ends_at=end), at) == expected, (at, case.name)
    assert invoke(row(starts_at=start), end + DAY) == "live"  # no end: live forever
    assert invoke(row(starts_at=start, ends_at=end, cancelled_at=start), end - EDGE) == "cancelled"
    freeze(patch, end - EDGE)  # the default clock path
    assert invoke(row(starts_at=start, ends_at=end)) == "live"
    freeze(patch, end)
    assert invoke(row(starts_at=start, ends_at=end)) == "ended"


def announcement_live_q(case, invoke, patch):
    from apps.space_controls.models import PlatformAnnouncement as A

    start, end = case.bounds
    make = lambda title, **values: A.objects.create(title=title, body="Census", **values).pk  # noqa: E731
    window = make("window", starts_at=start, ends_at=end)
    later = make("later", starts_at=end)
    open_ended = make("open", starts_at=start)
    make("cancelled", starts_at=start, cancelled_at=start)
    expected = ((start - EDGE, set()), (start, {window, open_ended}), (end - EDGE, {window, open_ended}),
                (end, {later, open_ended}), (end + EDGE, {later, open_ended}))
    for at, live in expected:
        assert set(A.objects.filter(invoke(at)).values_list("pk", flat=True)) == live, (at, case.name)


def day_text(case, invoke, patch):
    start, end = case.bounds
    space = case.space()
    tags = ZONES.get(case.name, ("EST",) * 3)
    for moment, day, clock, tag in ((start, case.date, "00:00", tags[0]), (case.now, case.date, "23:30", tags[1]),
                                    (end, case.date + DAY, "00:00", tags[2])):
        assert invoke(space, moment) == f"{day.isoformat()} {clock} {tag}", (moment, case.name)
    assert invoke(space, end - EDGE).startswith(case.date.isoformat() + " 23:59 "), case.name


def due_reminder(case, invoke, patch):
    """Reminders count elapsed 24-hour units to the stored instant; a passed instant owes nothing."""
    start, end = case.bounds
    state = NS(archive_on=end, purge_due_at=None, reminders_sent=[])
    assert invoke(state, end) is None and invoke(state, end + EDGE) is None
    assert invoke(state, end - EDGE) == ("archive", 1, ["archive:7", "archive:1"])
    assert invoke(state, end - 7 * DAY) == ("archive", 7, ["archive:7"])
    assert invoke(state, end - 7 * DAY - EDGE) is None  # eight days out: nothing owed yet
    # A local day is 23h or 25h across DST; the count is still whole elapsed days to the instant.
    owed = ("archive", 2, ["archive:7"]) if case.name == "fall" else ("archive", 1, ["archive:7", "archive:1"])
    assert invoke(state, start) == owed, case.name
    assert invoke(NS(archive_on=end, purge_due_at=end, reminders_sent=["archive:7", "archive:1"]), end - EDGE) is None
    purge = NS(archive_on=None, purge_due_at=end, reminders_sent=["purge:30"])
    # A key is owed once the days left are AT MOST its offset: at 30 days out only the 30-day notice is, and it is sent.
    assert invoke(purge, end - 30 * DAY) is None
    assert invoke(NS(archive_on=None, purge_due_at=end, reminders_sent=[]), end - 30 * DAY) == ("purge", 30, ["purge:30"])
    assert invoke(purge, end - 7 * DAY) == ("purge", 7, ["purge:7"])
    assert invoke(NS(archive_on=None, purge_due_at=None, reminders_sent=[]), end) is None
    freeze(patch, end - EDGE)
    assert invoke(state) == ("archive", 1, ["archive:7", "archive:1"])


def scheduled_world(case, **values):
    from apps.space_controls.models import SpaceControlState

    world = seed_world(case.now)
    return world.space, SpaceControlState.objects.create(makerspace=world.space, **values)


def run_archive(case, invoke, patch):
    """Not due strictly before ``archive_on``; due AT it, where an unscheduled-by-superadmin step is held and audited."""
    from apps.space_controls.models import SpaceControlState

    start, end = case.bounds
    _, state = scheduled_world(case, archive_on=end)
    for at in (start, end - EDGE):
        assert invoke(state.pk, now=at) is False
        fresh = SpaceControlState.objects.get(pk=state.pk)
        assert fresh.archive_on == end and fresh.reminders_sent == [], (at, case.name)
    assert invoke(state.pk, now=end) is False  # due, but nobody active schedules it: held once
    assert SpaceControlState.objects.get(pk=state.pk).reminders_sent == ["blocked"], case.name
    assert invoke(state.pk, now=end + EDGE) is False
    assert SpaceControlState.objects.get(pk=state.pk).reminders_sent == ["blocked"]  # audited once, not per sweep
    assert invoke(0, now=end) is False  # a vanished control row is a no-op


def run_purge(case, invoke, patch):
    """Not due strictly before ``purge_due_at``; AT it an unarchived space has its stale schedule cleared."""
    from apps.space_controls.models import SpaceControlState

    start, end = case.bounds
    _, state = scheduled_world(case, purge_due_at=end)
    for at in (start, end - EDGE):
        assert invoke(state.pk, now=at) is False
        assert SpaceControlState.objects.get(pk=state.pk).purge_due_at == end, (at, case.name)
    assert invoke(state.pk, now=end) is False
    assert SpaceControlState.objects.get(pk=state.pk).purge_due_at is None, case.name
    assert invoke(0, now=end) is False


_CASES = (
    ("space_controls.announcements", "status", announcement_status, False),
    ("space_controls.announcements", "live_q", announcement_live_q, True),
    ("space_controls.schedule_mail", "_day", day_text, False),
    ("space_controls.schedule_mail", "due_reminder", due_reminder, False),
    ("space_controls.services_schedule", "run_archive", run_archive, True),
    ("space_controls.services_schedule", "run_purge", run_purge, True),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness, _ in _CASES}
DATABASE_CASES = {key(module, name) for module, name, _, database in _CASES if database}
