"""The calendar-site derivation proves a canonical flow or refuses; it never guesses.

Only explicit-zone flows are derived. Implicit current-timezone reads, UTC-by-accident days and
unbound zone names stay unreviewed gaps.
"""
import ast

import pytest

from tests.census.adapters.d04_calendar import derive
from tests.census.inventory_census_D04 import Inventory


def classes(source):
    tree = ast.parse(source)
    visitor = Inventory("apps/demo/x.py", tree)
    visitor.visit(tree)
    return sorted((site.kind, (derive(site, source) or (None,))[0]) for site in visitor.sites)


IMPORTS = "from zoneinfo import ZoneInfo\nfrom django.utils import timezone\nfrom datetime import UTC\n"


@pytest.mark.parametrize("body, expected", [
    ("def f(space, at):\n    return at.astimezone(ZoneInfo(space.timezone)).date()\n",
     [("date-extraction", "explicit_zone_day"), ("zone-construction", "zone_from_configuration")]),
    ("def f(at):\n    return at.astimezone(UTC).date()\n", [("date-extraction", "explicit_utc_day")]),
    ("def f(at):\n    return timezone.now().date()\n", [("date-extraction", None)]),
    ("def f(at):\n    return at.date()\n", [("date-extraction", None)]),
    ("def f(space, at):\n    zone = ZoneInfo(space.timezone)\n    local = at.astimezone(zone)\n    return local.date()\n",
     [("date-extraction", "converted_local_name"), ("zone-construction", "zone_from_configuration")]),
    ("def f(at, zone):\n    local = at.astimezone(zone)\n    return local.date()\n", [("date-extraction", None)]),
    ("def f(at):\n    return timezone.localtime(at)\n", [("calendar-bypass", None)]),
    ("def f(space, at):\n    return timezone.localtime(at, ZoneInfo(space.timezone))\n",
     [("calendar-bypass", "explicit_zone_localtime"), ("zone-construction", "zone_from_configuration")]),
    ("def f():\n    return timezone.localdate()\n", [("calendar-bypass", None)]),
    ("def f(name):\n    return ZoneInfo(name)\n", [("zone-construction", None)]),
    ("def f(row):\n    return row['period'].date()\n", [("date-extraction", None)]),
    ("from django.db.models.functions import TruncDay\n"
     "def q(space):\n    return TruncDay('at', tzinfo=ZoneInfo(space.timezone))\n"
     "def f(row):\n    return row['period'].date()\n",
     [("date-extraction", "trunc_bucket_date"), ("zone-construction", "zone_from_configuration")]),
    # Round 6 additions: each is derived from its own data flow or refused.
    ("def f(space, at):\n    with timezone.override(space.timezone):\n        return timezone.localtime(at).isoformat()\n",
     [("calendar-bypass", "override_zone_localtime")]),
    ("def f(space, at):\n    with timezone.override(compute()):\n        return timezone.localtime(at)\n",
     [("calendar-bypass", None)]),
    ("def f(space, at):\n    with timezone.override(space.timezone):\n        pass\n    return timezone.localtime(at)\n",
     [("calendar-bypass", None)]),
    ("def f(space, at):\n    return to_local(space, at).date()\n", [("date-extraction", "converted_local_call")]),
    ("def f(at):\n    return timezone.localtime(at, timezone.get_default_timezone()).date()\n",
     [("calendar-bypass", "explicit_zone_localtime"), ("date-extraction", "converted_local_call")]),
    ("def _tz(a):\n    return ZoneInfo(a.timezone) if a else ZoneInfo('UTC')\n"
     "def f(a, at):\n    tz = _tz(a)\n    return at.astimezone(tz).date()\n",
     [("date-extraction", "explicit_zone_day"), ("zone-construction", "zone_from_configuration"),
      ("zone-construction", "zone_from_configuration")]),
    ("def _tz(a):\n    return a.zone\ndef f(a, at):\n    tz = _tz(a)\n    return at.astimezone(tz).date()\n",
     [("date-extraction", None)]),
    ("def f(zones, sid, at):\n    return timezone.localdate(at, ZoneInfo(zones.get(sid) or settings.TIME_ZONE))\n",
     [("calendar-bypass", "explicit_zone_localtime"), ("zone-construction", "zone_from_configuration")]),
    ("def f(zones, sid, at):\n    return timezone.localdate(at, ZoneInfo(zones.get(sid)))\n",
     [("calendar-bypass", None), ("zone-construction", None)]),
    # Round 8 additions.
    ("def f(space, at, bt):\n    start, end = (timezone.localtime(at, ZoneInfo(space.timezone)),\n"
     "                 timezone.localtime(bt, ZoneInfo(space.timezone)))\n    return start.date()\n",
     [("calendar-bypass", "explicit_zone_localtime")] * 2 + [("date-extraction", "converted_local_name")]
     + [("zone-construction", "zone_from_configuration")] * 2),
    ("def f(x):\n    start, end = window(x)\n    return start.date()\n", [("date-extraction", None)]),
    ("def f(x, at):\n    start, end = at, timezone.localtime(x, ZoneInfo(x.timezone))\n    return start.date()\n",
     [("calendar-bypass", "explicit_zone_localtime"), ("date-extraction", None), ("zone-construction", "zone_from_configuration")]),
    ("from datetime import datetime\ndef f(raw):\n    return datetime.strptime(raw, '%Y-%m-%d').date()\n",
     [("date-extraction", "parsed_calendar_string")]),
    ("def f(row):\n    return timezone.localtime(row.event_starts_at, ZoneInfo(row.event_timezone_name)).date()\n",
     [("calendar-bypass", "explicit_zone_localtime"), ("date-extraction", "converted_local_call"),
      ("zone-construction", "zone_from_configuration")]),
])
def test_derivation_cases(body, expected):
    assert classes(IMPORTS + body) == sorted(expected)
