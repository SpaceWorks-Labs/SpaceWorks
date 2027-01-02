"""Round 32A shard 09 (decisions 627, 996, 1023): the Schedule maintenance layer's window is half-open on LOCAL days.

``schedule._maintenance(actor, space, low, high)`` gets ``high`` = the exclusive local midnight after the last day. A maintenance schedule due on the last
window day is listed, one due the day after is not, and one due the day before ``first`` is not (the old code read ``to_local(high).date()`` and listed the day after).
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
NY = ZoneInfo("America/New_York")


def maintenance(invoke, case, patch):
    from apps.maintenance.models import MaintenanceSchedule
    own = tenants(mk_world(case))[0]
    space = own.space
    space.enabled_features = sorted(set(space.enabled_features or []) | {"machines.maintenance"})
    space.save(update_fields=["enabled_features"])
    machine = new_machine(space, "sched")[1]
    due = {offset: fill(MaintenanceSchedule, own.ctx, machine=machine, is_active=True, next_due=case.date + offset * DAY, interval_days=30)
           for offset in (-1, 0, 1)}
    low, high = (datetime.combine(case.date + offset, time.min, tzinfo=NY) for offset in (timedelta(0), DAY))
    found = {row["id"]: row["starts_at"] for row in invoke(own.actor, space, low, high)}
    assert set(found) == {due[0].pk}, (case.name, sorted(found), {offset: row.pk for offset, row in due.items()})
    assert found[due[0].pk] == low, case.name
    wide = {row["id"] for row in invoke(own.actor, space, low, datetime.combine(case.date + 3 * DAY, time.min, tzinfo=NY))}
    assert wide == {due[0].pk, due[1].pk}, (case.name, sorted(wide))  # a longer window ending at local midnight D+3 reaches D+1 but never D+3


_M = key("operations.schedule", "_maintenance")
CASES = {_M: callable_case(_M, maintenance)}
DATABASE_CASES = set(CASES)
