"""Round 11 lane ``mm`` shard 01 (decision 760): pure instant/day rules plus downtime, repair and booking windows.

Every witness runs the REAL function at the five scenarios (New York spring/fall DST, month, leap and year end).
Instant fields are compared at ``end - 1us`` / ``end`` / ``end + 1us`` where ``end`` is the next local midnight;
local-day rules are compared against ``case.date`` (the space's own day) so a UTC-date implementation fails.
"""
from datetime import timedelta
from types import SimpleNamespace

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mm_world_census_D04 import (
    bookable, booking, clock, downtime, edges3, local_clock, machines_world, new_machine)
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def schedule_blocks(case, invoke, patch):
    """``schedule_blocks``: a days schedule locks once ``next_due <= today - grace``, on the SPACE's calendar day."""
    today = case.date
    idle = dict(meters_on=False, reading=lambda: (0, 0))

    def row(due, **values):
        base = dict(is_active=True, blocks_use=True, trigger="days", next_due=due, usage_hours=None, job_count=None)
        return SimpleNamespace(**{**base, **values})

    assert invoke(row(today), today, 0, **idle) is True
    assert invoke(row(today + DAY), today, 0, **idle) is False
    assert invoke(row(today), today, None, **idle) is True  # no grace configured
    for grace in (1, 2, 30):
        assert invoke(row(today - timedelta(days=grace)), today, grace, **idle) is True, grace
        assert invoke(row(today - timedelta(days=grace) + DAY), today, grace, **idle) is False, grace
    assert invoke(row(today, is_active=False), today, 0, **idle) is False
    assert invoke(row(today, blocks_use=False), today, 0, **idle) is False
    usage = row(today + DAY, trigger="usage", usage_hours=5, job_count=3)
    assert invoke(usage, today, 0, meters_on=True, reading=lambda: (5, 0)) is True
    assert invoke(usage, today, 0, meters_on=True, reading=lambda: (4, 3)) is True
    assert invoke(usage, today, 0, meters_on=True, reading=lambda: (4, 2)) is False
    assert invoke(usage, today, 0, meters_on=False, reading=lambda: (99, 99)) is False  # meters off: no usage lock
    assert invoke(row(today, trigger="both", usage_hours=5), today, 0, meters_on=False, reading=lambda: (0, 0)) is True


def guest_expiry(case, invoke, patch):
    """``_guest_expiry``: validity is an absolute day count from ``now``, capped by the pass, never in the past."""
    from rest_framework.exceptions import ValidationError

    now = case.now
    kind = SimpleNamespace(validity_days=30)
    assert invoke(kind, SimpleNamespace(valid_until=None), now, None) == now + timedelta(days=30)
    assert invoke(SimpleNamespace(validity_days=None), SimpleNamespace(valid_until=None), now, None) is None
    capped = now + timedelta(days=10)
    assert invoke(kind, SimpleNamespace(valid_until=capped), now, None) == capped
    explicit = now + timedelta(days=2)
    assert invoke(kind, SimpleNamespace(valid_until=None), now, explicit) == explicit
    assert invoke(kind, SimpleNamespace(valid_until=now + EDGE), now, None) == now + EDGE
    for stale in (now, now - EDGE):
        try:
            invoke(kind, SimpleNamespace(valid_until=None), now, stale)
        except ValidationError:
            continue
        raise AssertionError(("expiry not in the future was accepted", stale))
    try:
        invoke(kind, SimpleNamespace(valid_until=now), now, None)  # a pass ending now leaves no future expiry
    except ValidationError:
        return
    raise AssertionError("a pass that ends now produced an expiry")


def attribution(case, invoke, patch):
    """``validate_attribution``: a logged start may be any past instant including now, never one microsecond ahead."""
    from datetime import datetime

    from rest_framework.exceptions import ValidationError

    machine = SimpleNamespace(makerspace_id=0)
    for at in (case.now, case.bounds[1]):
        clock(patch, at)
        assert invoke(machine, None, at) is None
        assert invoke(machine, None, at - EDGE) is None
        assert invoke(machine, None, None) is None
        bad = (at + EDGE, datetime(at.year, at.month, at.day, 1, 0), "yesterday")
        for started in bad:
            try:
                invoke(machine, None, started)
            except ValidationError:
                continue
            raise AssertionError(("future/naive/non-datetime start accepted", started))


def session_minutes(case, invoke, patch):
    """``get_minutes``: a live session reads whole elapsed minutes (absolute time) at the frozen clock."""
    from apps.machines.serializers_sessions import MemberSessionSerializer

    start, end = case.bounds
    live = SimpleNamespace(ended_at=None, started_at=start)
    day_minutes = {"spring": 1380, "fall": 1500}.get(case.name, 1440)  # the local day's true length
    for at, minutes in ((end - EDGE, day_minutes - 1), (end, day_minutes), (end + EDGE, day_minutes),
                        (start - DAY, 0), (start + timedelta(seconds=59), 0), (start + timedelta(seconds=60), 1)):
        clock(patch, at)
        assert invoke(MemberSessionSerializer(), live) == minutes, at


def answered_anchor(case, invoke, patch):
    """``answered_anchor``: a place is kept for exactly ``KEEP_PLACE_DAYS`` of ABSOLUTE time, then moves to ``now``."""
    from apps.machines.job_policy import KEEP_PLACE_DAYS
    assert KEEP_PLACE_DAYS == 3  # the length itself: a changed number fails
    from apps.machines.job_policy import KEEP_PLACE_DAYS

    now, created = case.bounds[1], case.bounds[0]
    row = SimpleNamespace(queued_at=None, created_at=created)
    queued = SimpleNamespace(queued_at=created + timedelta(hours=1), created_at=created)
    window = timedelta(days=KEEP_PLACE_DAYS)
    assert invoke(row, now - window, now=now) == created  # exactly at the window: place kept
    assert invoke(row, now - window - EDGE, now=now) == now  # one microsecond past it: moves
    assert invoke(queued, now - window, now=now) == created + timedelta(hours=1)
    assert invoke(row, None, now=now) == created
    clock(patch, now)
    assert invoke(row, now - window - EDGE) == now  # the default clock path


def downtime_summary(case, invoke, patch):
    """``summary``: uptime/MTTR over an absolute window; a period ending at or before its start is ignored, one just after counts."""
    w = machines_world(case, "sum")
    start, end = w.start, w.end
    since = end - DAY
    downtime(w.machine, start, end)
    downtime(w.machine, since - timedelta(hours=1), since - EDGE, kind="offline")  # ended before the window
    downtime(w.machine, since - timedelta(hours=1), since)  # ends exactly at the window start: ignored
    downtime(w.machine, since - timedelta(hours=1), since + EDGE)  # one microsecond inside it: counted
    day_seconds = {"spring": 82800, "fall": 90000}.get(case.name, 86400)
    down = min(day_seconds, 86400)
    summary = invoke(w.machine, days=1, now=end)
    assert summary["periods"] == 2, summary
    assert summary["uptime_percent"] == round(100 * (86400 - down) / 86400, 1), summary
    assert summary["mean_hours_to_repair"] == round((day_seconds + 3600 + EDGE.total_seconds()) / 2 / 3600, 1), summary
    assert invoke(new_machine(w.stranger.space, "foreign")[1], days=1, now=end)["periods"] == 0  # per machine


def downtime_track(case, invoke, patch):
    """``track``: the ledger stamps open/close with the clock at the moment of the status change."""
    from apps.machines.models import MachineDowntime

    for at in edges3(case):
        w = machines_world(case, "track")
        clock(patch, at)
        opened = invoke(w.machine, "idle", "maintenance", actor=w.staff, reason="belt")
        assert (opened.started_at, opened.kind, opened.ended_at) == (at, "maintenance", None), at
        assert invoke(w.machine, "maintenance", "maintenance", actor=w.staff) is None  # no change, no row
        later = at + timedelta(hours=1)
        clock(patch, later)
        switched = invoke(w.machine, "maintenance", "offline", actor=w.staff)
        assert MachineDowntime.objects.get(pk=opened.pk).ended_at == later, at
        assert (switched.kind, switched.started_at) == ("offline", later), at
        invoke(w.machine, "offline", "idle", actor=w.staff)
        assert MachineDowntime.objects.get(pk=switched.pk).ended_at == later, at
        assert not MachineDowntime.objects.filter(machine=w.machine, ended_at__isnull=True).exists()
        assert not MachineDowntime.objects.filter(makerspace=w.stranger.space).exists()


def refuse_if_under_repair(case, invoke, patch):
    """``refuse_if_under_repair``: a booking is refused only when it overlaps ``(started, expected_back)`` strictly."""
    from apps.bookings.exceptions import MachineUnderRepair
    from apps.machines.models import Machine

    def refused(machine, starts, ends):
        try:
            invoke(machine, starts, ends)
        except MachineUnderRepair:
            return True
        return False

    w = machines_world(case, "repair")
    hour = timedelta(hours=1)
    assert refused(w.machine, w.end - hour, w.end) is False  # in service: nothing to refuse
    Machine.objects.filter(pk=w.machine.pk).update(status="maintenance")
    w.machine.refresh_from_db()
    assert refused(w.machine, w.end, w.end + hour) is True  # under repair with no ledger row: always refused
    downtime(w.machine, w.start, expected_back=w.end)
    assert refused(w.machine, w.end - EDGE, w.end + hour) is True  # starts before the expected-back instant
    assert refused(w.machine, w.end, w.end + hour) is False  # starts exactly when it is back
    assert refused(w.machine, w.start - hour, w.start) is False  # ends exactly when the repair began
    assert refused(w.machine, w.start - hour, w.start + EDGE) is True
    _, open_ended = new_machine(w.space, "repair-open", status="maintenance")
    downtime(open_ended, w.start)
    assert refused(open_ended, w.end + 5 * DAY, w.end + 6 * DAY) is True  # no expected-back: open ended


def bookings_in_repair(case, invoke, patch):
    """``bookings_in_repair``: pending/confirmed bookings that END after ``now`` and START before expected-back."""
    w = machines_world(case, "inrep")
    hour = timedelta(hours=1)
    resource = bookable(w.space, w.machine, w.kind)
    inside = booking(resource, w.member, w.end - hour, w.end)
    later = booking(resource, w.member, w.end, w.end + hour, status="pending")
    booking(resource, w.member, w.end + 2 * hour, w.end + 3 * hour, status="cancelled")
    other = new_machine(w.stranger.space, "foreign")
    foreign = bookable(w.stranger.space, other[1], other[0])
    booking(foreign, w.member, w.end - hour, w.end)
    assert [row.pk for row in invoke(w.machine, now=w.end - EDGE)] == [inside.pk, later.pk]
    assert [row.pk for row in invoke(w.machine, now=w.end)] == [later.pk]  # ending AT now is over
    assert [row.pk for row in invoke(w.machine, w.end, now=w.end - EDGE)] == [inside.pk]  # starts AT back: after it
    assert [row.pk for row in invoke(w.machine, w.end + EDGE, now=w.end - EDGE)] == [inside.pk, later.pk]
    clock(patch, w.end)
    assert [row.pk for row in invoke(w.machine)] == [later.pk]  # the default clock path


def live_bookings(case, invoke, patch):
    """``live_bookings``: a booking covers ``starts_at <= at < ends_at`` (start inclusive, end exclusive)."""
    w = machines_world(case, "live")
    resource = bookable(w.space, w.machine, w.kind)
    held = booking(resource, w.member, w.start, w.end)
    for at, live in ((w.start - EDGE, []), (w.start, [held.pk]), (w.end - EDGE, [held.pk]), (w.end, []),
                     (w.end + EDGE, [])):
        assert [row.pk for row in invoke(w.machine, at)] == live, at
    clock(patch, w.end - EDGE)
    assert [row.pk for row in invoke(w.machine)] == [held.pk]
    other = new_machine(w.space, "unbooked")[1]
    assert list(invoke(other, w.start)) == []


def expected_back_on(case, invoke, patch):
    """``get_expected_back_on``: the public date is the SPACE's local day of the expected-back instant."""
    from apps.machines.models import Machine
    from apps.machines.serializers_public_detail import PublicMachineDetailSerializer

    w = machines_world(case, "back")
    serializer = PublicMachineDetailSerializer()
    assert invoke(serializer, w.machine) is None  # in service: no date
    Machine.objects.filter(pk=w.machine.pk).update(status="maintenance")
    w.machine.refresh_from_db()
    assert invoke(serializer, w.machine) is None  # no ledger row yet
    row = downtime(w.machine, w.start, expected_back=w.end - EDGE)
    assert invoke(serializer, w.machine) == case.date
    from apps.machines.models import MachineDowntime
    MachineDowntime.objects.filter(pk=row.pk).update(expected_back_at=w.end)
    assert invoke(serializer, w.machine) == case.date + DAY  # the next local midnight is the next local day
    MachineDowntime.objects.filter(pk=row.pk).update(expected_back_at=w.start)
    assert invoke(serializer, w.machine) == case.date


def blocking_schedules(case, invoke, patch):
    """``blocking_schedules``: 'today' is the space's local date, so a UTC-date reading locks a day early/late."""
    from apps.maintenance.models import MaintenanceSchedule

    w = machines_world(case, "lock")
    today = case.date

    def make(due, **values):
        return MaintenanceSchedule.objects.create(machine=w.machine, description="belt", interval_days=7,
                                                  next_due=due, blocks_use=True, trigger="days", **values)

    due_today, due_tomorrow = make(today), make(today + DAY)
    make(today - DAY, is_active=False)  # an inactive overdue schedule never locks
    assert [row.pk for row in invoke(w.machine, today=today)] == [due_today.pk]
    assert {row.pk for row in invoke(w.machine, today=today + DAY)} == {due_today.pk, due_tomorrow.pk}
    local_clock(patch, case.now)  # late evening New York = already the next UTC day
    assert [row.pk for row in invoke(w.machine)] == [due_today.pk]
    local_clock(patch, w.end - EDGE)
    assert [row.pk for row in invoke(w.machine)] == [due_today.pk]
    local_clock(patch, w.end)  # local midnight: the next local day begins
    assert {row.pk for row in invoke(w.machine)} == {due_today.pk, due_tomorrow.pk}
    assert list(invoke(new_machine(w.space, "clean")[1], today=today)) == []


_WITNESSES = (
    ("machines.lockout", "schedule_blocks", schedule_blocks, False),
    ("machines.induction", "_guest_expiry", guest_expiry, False),
    ("machines.usage_attribution", "validate_attribution", attribution, False),
    ("machines.serializers_sessions", "MemberSessionSerializer.get_minutes", session_minutes, False),
    ("machines.job_order", "answered_anchor", answered_anchor, False),
    ("machines.downtime", "summary", downtime_summary, True),
    ("machines.downtime", "track", downtime_track, True),
    ("machines.booking_gate", "refuse_if_under_repair", refuse_if_under_repair, True),
    ("machines.booking_gate", "bookings_in_repair", bookings_in_repair, True),
    ("machines.booking_gate", "live_bookings", live_bookings, True),
    ("machines.serializers_public_detail", "PublicMachineDetailSerializer.get_expected_back_on", expected_back_on, True),
    ("machines.lockout", "blocking_schedules", blocking_schedules, True),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness, _ in _WITNESSES}
DATABASE_CASES = {key(module, name) for module, name, _, database in _WITNESSES if database}
