"""Round 15 lane A shard 01 (decisions 760, 898): pure clock helpers, proved without a database.

Every expectation is computed independently from the scenario instants / ``zoneinfo``, never from the code under test:

* ``events.services_recurrence.occurrences``  an occurrence stays listed until ``duration`` has ELAPSED (``start >= now - duration``, inclusive); a wall time that does not exist (the spring gap) is skipped
* ``events.services_recurrence._timezone``  resolves an IANA name to the zone whose offset on the scenario day is the New York one, and refuses an unknown name
* ``devices.services_adapter_core.cache_keys``  the previous signing key stays published while fewer than GRACE_DAYS ELAPSED days have passed since the rotation (``now - rotated < grace``, epoch seconds)
* ``events.submissions.stage_notices.reminder_revision``  a deadline's revision is its epoch MINUTE (floor): a deadline moved by a second inside the minute is not a new reminder
* ``encryption.cache.DekCache.get``  a cached key lives strictly before ``set time + ttl`` on the monotonic clock
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from unittest import mock
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")


def _exists(day, wall):
    value = datetime.combine(day, wall, tzinfo=NY)
    return value.astimezone(dt_timezone.utc).astimezone(NY).replace(tzinfo=None) == value.replace(tzinfo=None)


def occurrences(invoke, case, patch):
    end = case.bounds[1]
    duration = timedelta(minutes=60)

    def series(wall):
        return NS(recurrence_rule="FREQ=DAILY", dtstart_local_date=case.date, dtstart_local_time=wall,
                  recurrence_timezone="America/New_York", duration_minutes=60, revision=1)

    for now, present in ((end + duration, True), (end + duration + EDGE, False)):
        starts = {row.starts_at for row in invoke(series(time(0, 0)), now=now)}
        assert (end in starts) is present, (case.name, now)
        assert all(value.astimezone(NY).time() == time(0, 0) for value in starts), case.name
    first = datetime.combine(case.date, time(0, 0), tzinfo=NY).astimezone(dt_timezone.utc)
    got = [row.local_start.date() for row in invoke(series(time(2, 30)), now=first)][:4]
    want = [day for day in (case.date + timedelta(days=n) for n in range(6)) if _exists(day, time(2, 30))][:4]
    assert got == want, (case.name, got, want)


def timezone_name(invoke, case, patch):
    from rest_framework import serializers
    zone = invoke("America/New_York")
    # The scenario's day end is the next New York midnight: the resolved zone must read that UTC instant as 00:00 local.
    assert case.bounds[1].astimezone(zone).replace(tzinfo=None).time() == time(0, 0), case.name
    assert case.bounds[0].astimezone(zone).replace(tzinfo=None).time() == time(0, 0), case.name
    for bad in ("Not/AZone", "", None):
        try:
            invoke(bad)
        except serializers.ValidationError:
            continue
        raise AssertionError((case.name, bad))


def cache_keys(invoke, case, patch):
    from django.conf import settings
    rotated = int(case.bounds[1].timestamp())
    grace = 3 * 86400
    patch.setattr(settings, "ADAPTER_CACHE_KEY_VERSION", 2, raising=False)
    patch.setattr(settings, "ADAPTER_CACHE_KEY_ROTATED_AT", rotated, raising=False)
    patch.setattr(settings, "ADAPTER_CACHE_KEY_GRACE_DAYS", 3, raising=False)
    for now, previous in ((rotated + grace - 1, True), (rotated + grace, False), (rotated + grace + 1, False)):
        statuses = [row["status"] for row in invoke(now)]
        assert statuses == (["current", "previous"] if previous else ["current"]), (case.name, now)


def reminder_revision(invoke, case, patch):
    end = case.bounds[1]
    minute = int(end.timestamp()) // 60
    assert invoke(NS(deadline=end)) == minute, case.name
    assert invoke(NS(deadline=end - EDGE)) == minute - 1, case.name
    assert invoke(NS(deadline=end + timedelta(seconds=59))) == minute, case.name
    assert invoke(NS(deadline=None)) == 0


def dek_cache_get(invoke, case, patch):
    from django.conf import settings
    from apps.encryption.cache import DekCache
    patch.setattr(settings, "PII_DEK_CACHE_TTL_SECONDS", 30, raising=False)
    cache, token = DekCache(), "k"
    with mock.patch("apps.encryption.cache.monotonic", return_value=1000.0):
        cache.set(token, b"dek")
    for tick, alive in ((1029.999999, True), (1030.0, False)):
        with mock.patch("apps.encryption.cache.monotonic", return_value=tick):
            got = invoke(cache, token)
        assert (got == b"dek") is alive, (case.name, tick)


_S, _T, _A, _N, _C = ("events.services_recurrence", "events.services_recurrence", "devices.services_adapter_core",
                      "events.submissions.stage_notices", "encryption.cache")
CASES = {
    key(_S, "occurrences"): callable_case(key(_S, "occurrences"), occurrences),
    key(_T, "_timezone"): callable_case(key(_T, "_timezone"), timezone_name),
    key(_A, "cache_keys"): callable_case(key(_A, "cache_keys"), cache_keys),
    key(_N, "reminder_revision"): callable_case(key(_N, "reminder_revision"), reminder_revision),
    key(_C, "DekCache.get"): callable_case(key(_C, "DekCache.get"), dek_cache_get),
}
