"""space-clock-r2 F2, decision 2339: the server's clock-change rule, pinned on the same table the browser's
`wallTimeToIso` is tested against (frontend/src/lib/wallTimeToIso.clockChange.spaceClockR2.test.ts). A time that
comes twice is the first; a time that does not exist moves forward by the length of the gap. DB-free."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from apps.makerspaces.local_time import local_wall_to_utc

CASES = [
    ("America/New_York", "2026-03-08T02:00", "2026-03-08T07:00"),
    ("America/New_York", "2026-03-08T02:30", "2026-03-08T07:30"),
    ("America/New_York", "2026-03-08T02:59", "2026-03-08T07:59"),
    ("America/New_York", "2026-11-01T01:30", "2026-11-01T05:30"),
    ("America/New_York", "2026-07-01T09:00", "2026-07-01T13:00"),
    ("Europe/Berlin", "2026-03-29T02:30", "2026-03-29T01:30"),
    ("Europe/Berlin", "2026-10-25T02:30", "2026-10-25T00:30"),
    ("America/Santiago", "2026-09-06T00:00", "2026-09-06T04:00"),
    ("America/Santiago", "2026-09-06T00:30", "2026-09-06T04:30"),
    ("America/Santiago", "2026-04-04T23:30", "2026-04-05T02:30"),
    ("Australia/Lord_Howe", "2026-10-04T02:15", "2026-10-03T15:45"),
    ("Australia/Lord_Howe", "2026-04-05T01:45", "2026-04-04T14:45"),
    ("Pacific/Chatham", "2026-09-27T03:00", "2026-09-26T14:15"),
    ("Pacific/Chatham", "2026-04-05T03:00", "2026-04-04T13:15"),
    ("Pacific/Chatham", "2026-12-20T02:15", "2026-12-19T12:30"),
    ("Pacific/Apia", "2011-12-30T12:00", "2011-12-30T22:00"),
    ("Asia/Kolkata", "2026-12-20T02:15", "2026-12-19T20:45"),
]


@pytest.mark.parametrize("zone,typed,utc", CASES)
def test_the_server_reads_the_clock_change_night_as_the_browser_does(zone, typed, utc):
    instant = local_wall_to_utc(SimpleNamespace(timezone=zone), datetime.fromisoformat(typed))
    assert instant.strftime("%Y-%m-%dT%H:%M") == utc
