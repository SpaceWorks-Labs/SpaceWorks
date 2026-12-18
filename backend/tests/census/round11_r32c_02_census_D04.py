"""Round 32 lane C, shard 02 (decisions 627, 760, 1016): maintenance schedules - local-day due dates and reminder discovery.

One persisted ``tests.maintenance.l16_helpers.world`` (a New York tenant here), real rows made through the product services.

* ``repairs.maintenance_subjects.run``  a logged run moves ``next_due`` to the space's LOCAL date of the run instant plus the interval; with the clock at ``end - 1us`` and ``end`` of the
  scenario day the local date differs by one, in every scenario
* ``reminders_subjects._discover``  (items and rooms) the same occurrence rule as the machine one: ``due_soon`` while ``today <= next_due <= today + 1`` from the local midnight of
  ``next_due - 1``, ``overdue`` once ``next_due < today`` from the local midnight of ``next_due + 1``; the instants are exactly the scenario's local midnight
* ``calendar_feed.schedule_components``  an event is the schedule's DATE (``dtstart``) and the next calendar date (``dtend``), so month, leap and year ends never roll through UTC
"""
from datetime import date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mm_world_census_D04 import clock
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
NY = ZoneInfo("America/New_York")


def world(case, tag):
    from apps.makerspaces.models import Makerspace
    from tests.maintenance.l16_helpers import switch, world as l16
    w = l16(tag + "-" + uuid4().hex[:5])
    Makerspace.objects.filter(pk=w.space.pk).update(timezone="America/New_York")
    w.space.refresh_from_db()
    switch(w.space, on=("inventory.maintenance_reminders", "bookings.room_maintenance_reminders"))
    return w


def run_next_due(invoke, case, patch):
    from apps.maintenance.repairs import maintenance_subjects as subjects
    w = world(case, "r32c-run")
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        row = subjects.create_schedule(w.manager, w.space, subject_type="inventory_product", subject=w.product,
                                       description="Clean tips", interval_days=30, next_due=case.date)
        clock(patch, at)
        invoke(w.manager, row, summary="done")
        row.refresh_from_db()
        assert row.next_due == at.astimezone(NY).date() + timedelta(days=30), (case.name, at, row.next_due)


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def discover_items(invoke, case, patch):
    from apps.maintenance.repairs import maintenance_subjects as subjects
    from apps.maintenance.reminders_subjects import ITEMS, ROOMS
    w = world(case, "r32c-disc")
    end = case.bounds[1]
    for area, subject_type, subject in ((ITEMS, "inventory_product", w.product), (ROOMS, "bookable_space", w.room)):
        now_day = subjects.create_schedule(w.manager, w.space, subject_type=subject_type, subject=subject,
                                           description="Overdue after today", interval_days=30, next_due=case.date)
        later = subjects.create_schedule(w.manager, w.space, subject_type=subject_type, subject=subject,
                                         description="Due soon from tomorrow", interval_days=30, next_due=case.date + 2 * DAY)
        mine = {f"{now_day.pk}:{now_day.next_due}", f"{later.pk}:{later.next_due}"}
        before = {(f"{now_day.pk}:{now_day.next_due}", "due_soon"): _midnight(case.date - DAY)}
        after = {(f"{now_day.pk}:{now_day.next_due}", "overdue"): end, (f"{later.pk}:{later.next_due}", "due_soon"): end}
        for at, expected in ((end - EDGE, before), (end, after), (end + EDGE, after)):
            got = {(row.subject, row.kind): row.due_at for row in invoke(w.space, at, 100, None, area=area) if row.subject in mine}
            assert got == expected, (case.name, area, at, got)


def feed_dates(invoke, case, patch):
    from apps.maintenance.models import MaintenanceSchedule
    w = world(case, "r32c-feed")
    row = MaintenanceSchedule.objects.create(machine=w.machine, description="census", interval_days=30,
                                             next_due=case.date, trigger="days")
    components = [c for c in invoke(w.manager, w.space) if str(c["uid"]) == f"maintenance-{w.space.pk}-{row.pk}@spaceworks"]
    assert len(components) == 1, case.name
    start, stop = components[0]["dtstart"].dt, components[0]["dtend"].dt
    assert isinstance(start, date) and not isinstance(start, datetime), case.name
    assert (start, stop) == (case.date, case.date + DAY), (case.name, start, stop)


_R, _D, _F = (key("maintenance.repairs.maintenance_subjects", "run"), key("maintenance.reminders_subjects", "_discover"),
              key("maintenance.calendar_feed", "schedule_components"))
CASES = {_R: callable_case(_R, run_next_due), _D: callable_case(_D, discover_items), _F: callable_case(_F, feed_dates)}
DATABASE_CASES = set(CASES)
