"""Round 11 round-9 shard 06 (decision 832): a tenant-local day read from the clock.

* ``managed_hosting.limits_console._daily_notifications``  "today's" per-channel counters are the rows whose ``day`` is the
  SPACE's local date of ``timezone.now()``. At ``end - 1us`` of the scenario day the New York date is still that day while the
  UTC date has already moved on (spring: 03:59Z next day), and at ``end`` the local date moves too, so a UTC-date read
  returns the wrong row at the first clock and the right one by accident at the second; one counter per neighbouring day
  and per channel makes the verdict exact. Another tenant's counter for the same day never appears.
* ``payments.views_finance._range``  the finance range defaults to the space's LOCAL today and turns the inclusive ``from`` /
  ``to`` dates into ``[local midnight of from, local midnight of to + 1 day)``; the oracle is a ``zoneinfo`` midnight, so a
  spring / fall day is 23 / 25 hours and the clock one microsecond before the local midnight is still the old day
* ``operations.cloud_jobs.journal.claim``  a scheduled task may be claimed once ``next_due_at <= now`` (``due_lte``); before
  that it answers ``not_due`` and stays idle. Each probe claims a FRESH idle row, because a claim moves it to running
"""
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module, mk_world
from tests.census.round11_r8_world_census_D04 import ZERO, liveness
from tests.census.scenarios_census_D04 import EDGE, key


def daily_counters(invoke, case, patch):
    from apps.integrations.models import DailyNotificationCounter
    world = mk_world(case)
    day, one = case.date, timedelta(days=1)
    for owner in (world.space, world.stranger.space):
        for offset, channel, count in ((-1, "slack", 1), (0, "slack", 2), (0, "discord", 3), (1, "slack", 4)):
            DailyNotificationCounter.objects.create(makerspace=owner, channel=channel, day=day + offset * one, count=count)
    start, end = case.bounds
    for clock, expected in ((start, {"slack": 2, "discord": 3}), (end - EDGE, {"slack": 2, "discord": 3}),
                            (end, {"slack": 4})):
        patch.setattr(timezone, "now", lambda clock=clock: clock)
        assert invoke(world.space) == expected, (case.name, clock)


def midnight(day):
    return datetime.combine(day, time.min, tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)


def finance_range(invoke, case, patch):
    from apps.makerspaces import local_time
    from rest_framework.exceptions import ValidationError
    space, day, one = case.space(), case.date, timedelta(days=1)
    start, end = case.bounds
    explicit = NS(query_params={"from": day.isoformat(), "to": day.isoformat()})
    assert invoke(explicit, space) == (day, day, (start, end)), (case.name, "one explicit local day")
    for clock, today in ((start, day), (end - EDGE, day), (end, day + one)):
        freeze_module(patch, local_time, clock)
        first = (today.replace(day=1) - timedelta(days=330)).replace(day=1)
        got = invoke(NS(query_params={}), space)
        assert got == (first, today, (midnight(first), midnight(today + one))), (case.name, clock)
    with pytest.raises(ValidationError):
        invoke(NS(query_params={"from": (day + one).isoformat(), "to": day.isoformat()}), space)


def _idle_task(tenant, value):
    from apps.operations.models_cloud_jobs import CloudTaskState
    return CloudTaskState.objects.create(key="r9-claim-" + uuid4().hex[:12], status="idle", next_due_at=value)


def _claim(invoke, tenant, at, row):
    claimed, _code = invoke(NS(key=row.key), NS(check=lambda: None))
    return [claimed.pk] if claimed is not None else []


_OPERATION = key("managed_hosting.limits_console", "_daily_notifications")
_CLAIM = key("operations.cloud_jobs.journal", "claim")
_RANGE = key("payments.views_finance", "_range")
CASES = {_OPERATION: callable_case(_OPERATION, daily_counters), _RANGE: callable_case(_RANGE, finance_range),
         _CLAIM: liveness(_CLAIM, ((_idle_task, "due_lte", ZERO),), _claim, scoped=False, per_probe=True)}
DATABASE_CASES = {_OPERATION, _CLAIM}
