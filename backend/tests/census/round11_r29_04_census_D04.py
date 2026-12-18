"""Round 29 shard 04 (decisions 627, 760, 996): volunteer hours are dated on the space's LOCAL calendar.

* ``makerspaces.volunteer_hours.log_hours``  hours may be logged for the space's local today but not a later local day: with the clock at ``end - 1us`` of the New York scenario
  day the date ``D`` is accepted and ``D + 1`` refused (``worked_on``); at ``end`` (next local midnight) ``D + 1`` is accepted and ``D + 2`` refused. A staff entry stamps
  ``reviewed_at`` with the call instant.
"""
from datetime import timedelta

from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r27_01_census_D04 import member_at
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_mk_world_census_D04 import freeze_module, mk_world
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def hours_dates(invoke, case, patch):
    from apps.makerspaces import local_time
    end = case.bounds[1]
    own, _ = tenants(mk_world(case))
    row = member_at(own, case.now - 90 * DAY)
    for at, date, allowed in ((end - EDGE, case.date, True), (end - EDGE, case.date + DAY, False), (end, case.date + DAY, True), (end, case.date + 2 * DAY, False)):
        freeze(patch, at)
        freeze_module(patch, local_time, at)  # ``local_now`` is not ``timezone.now``
        try:
            entry = invoke(own.actor, own.space, row.user, minutes=30, worked_on=date, by_staff=True)
        except ValidationError as refusal:
            assert not allowed and "worked_on" in refusal.detail, (case.name, at, date, refusal.detail)
        else:
            assert allowed and entry.reviewed_at == at, (case.name, at, date, "a future local day was accepted or the stamp is not the clock")


_V = "makerspaces.volunteer_hours"
CASES = {key(_V, "log_hours"): callable_case(key(_V, "log_hours"), hours_dates)}
DATABASE_CASES = set(CASES)
