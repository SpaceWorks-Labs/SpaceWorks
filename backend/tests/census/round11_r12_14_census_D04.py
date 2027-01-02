"""Round 12 shard 14 (decisions 832, 898): the machine warranty-expiry report - local TODAY and local-date range bounds.

``reports_machine_health.build_warranty_expiry`` prices ``days_until_expiry`` against the space's LOCAL date and turns the report range into LOCAL dates
(``start.astimezone(zone).date()`` inclusive, ``end.astimezone(zone).date()`` exclusive). One tenant, three machines whose warranty expires the day before / on / after the New York
scenario day; the clock sits at ``end - 1us`` (still the scenario day) and AT ``end`` (the next local day), and the range is the scenario day's own bounds.
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def warranty_expiry(invoke, case, patch):
    from apps.warranty.models import Warranty
    start, end = case.bounds
    own = tenants(mk_world(case))[0]
    machines = {}
    for offset in (-1, 0, 1):
        _kind, machine = new_machine(own.space, "w")
        fill(Warranty, own.ctx, makerspace=own.space, machine=machine, warranty_expires_on=case.date + offset * DAY)
        machines[offset] = machine.pk
    for shift, today in ((-EDGE, case.date), (timedelta(0), case.date + DAY)):
        freeze(patch, end + shift)
        days = {row["machine_id"]: row["days_until_expiry"] for row in invoke(own.space.pk, actor=own.actor).records}
        for offset, pk in machines.items():
            assert days[pk] == (case.date + offset * DAY - today).days, (case.name, shift, offset)
    in_range = {row["machine_id"] for row in invoke(own.space.pk, actor=own.actor, date_range=(start, end)).records}
    assert in_range == {machines[0]}, case.name


_H = "operations.reports_machine_health"
CASES = {key(_H, "build_warranty_expiry"): callable_case(key(_H, "build_warranty_expiry"), warranty_expiry)}
DATABASE_CASES = set(CASES)
