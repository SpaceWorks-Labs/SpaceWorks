"""Round 11 round-8 shard 09 (decision 832): the tenant calendar day and a rolling public-calendar window.

* ``limits_usage._emails``  today's sent-email counter is the row of the MAKERSPACE-LOCAL date (``to_local(now).date()``), not
  the UTC date. The counter day is the New York date of ``end - 1us`` (the scenario day's last instant): it is reported at
  ``end - 1us`` and gone from ``end`` on, in all five scenarios (in each of them the UTC date of that instant differs from the
  New York date, so a UTC day would miss the row)
* ``calendar_feed_combined.render_public_listing``  the public calendar keeps an event for 30 days after it ends
  (``ends_at >= now - 30d``): stored at ``end - 30d`` the three probes decide ``live_gte``; an UNLISTED event is never published
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from tests.census.round11_r8_world_census_D04 import EDGE_DAY, ZERO, liveness
from tests.census.round11_r8_03_census_D04 import _listed, _unlisted
from tests.census.scenarios_census_D04 import key

KEEP = timedelta(days=30)


def _counter(tenant, value):
    from apps.integrations.models import DailyEmailCounter
    day = (value - EDGE_DAY).astimezone(ZoneInfo("America/New_York")).date()
    return DailyEmailCounter.objects.create(makerspace=tenant.space, day=day, count=3)


def _sent_today(invoke, tenant, at, row):
    return [row.pk] if invoke(tenant.space) else []


def _published(invoke, tenant, at, row):
    return [row.pk] if row.title.encode() in invoke(tenant.space) else []


_TABLE = (
    ("makerspaces.limits_usage", "_emails", ((_counter, "live_gt", ZERO),), _sent_today, {"scoped": False}),
    ("events.calendar_feed_combined", "render_public_listing",
     ((_listed, "live_gte", KEEP), (_unlisted, "never", KEEP)), _published, {"scoped": False}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)
