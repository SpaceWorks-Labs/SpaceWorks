"""Round 21 shard 04 (decision 627): events judging / website rows that bucket by the SPACE-LOCAL day.

* ``prize_outcomes._row``  ``happened_on`` of a prize outcome is the local date of the clock in the space's zone (New York), never the UTC date: one microsecond
  before the local midnight it is still the scenario day, at the local midnight it is the next day
"""
from datetime import timedelta, timezone as dt_timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def prize_row(invoke, case, patch):
    """The REAL ``_row`` runs; only its INSERT is intercepted (an award needs a snapshot/team chain that is irrelevant to the date), the kwargs are the oracle."""
    from types import SimpleNamespace as NS
    from apps.events.judging import prize_outcomes
    from apps.events.models import Event
    tenant = tenants(mk_world(case))[0]
    end = case.bounds[1]
    event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=end - 30 * DAY, ends_at=end + 30 * DAY)
    created = []
    sink = NS(create=lambda **values: (created.append(values), NS(**values))[1])
    patch.setattr(prize_outcomes, "HackathonPrizeOutcome", NS(objects=sink))  # the module global, never the model's manager descriptor
    for at, local in zip((end - EDGE, end, end + EDGE), (case.date, case.date + DAY, case.date + DAY), strict=True):
        freeze(patch, at)
        row = invoke(event, object(), "fulfilled", tenant.actor)
        assert row.happened_on == local, (case.name, at, row.happened_on, local)
        if at < end:
            assert at.astimezone(dt_timezone.utc).date() != local, (case.name, "UTC date differs here")
        assert invoke(event, object(), "fulfilled", tenant.actor, happened_on=case.date).happened_on == case.date, (case.name, at)
    assert all(values["makerspace"] == tenant.space and values["event"] == event for values in created), case.name


_P = key("events.judging.prize_outcomes", "_row")
CASES = {_P: callable_case(_P, prize_row)}
DATABASE_CASES = set(CASES)
