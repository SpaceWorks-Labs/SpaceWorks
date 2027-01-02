"""line-operations-01-r2 F2 (decision 2082), database-free: evidence rollup buckets follow the space's local day."""
from datetime import UTC, datetime
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.operations.report_rollup_zones import (
    boundary_at_or_before, next_boundary, planned_segments, record_zone, segments, zone_at,
)

KOLKATA, NEW_YORK = "Asia/Kolkata", "America/New_York"


def at(*parts):
    return datetime(*parts, tzinfo=UTC)


def label(zones, bucket_start):
    return timezone.localtime(bucket_start, ZoneInfo(zone_at(zones, bucket_start))).date()


def test_fresh_cursor_buckets_by_local_day():
    cursor = NS(bucket_zones=[], rolled_through=None)
    assert record_zone(cursor, NS(timezone=KOLKATA)) is True
    zones = segments(cursor)
    event = at(2026, 6, 30, 20)  # 01:30 on 1 July in Kolkata
    start = boundary_at_or_before(zones, event)
    assert start == at(2026, 6, 30, 18, 30) and next_boundary(zones, start) == at(2026, 7, 1, 18, 30)
    assert label(zones, start).isoformat() == "2026-07-01"


def test_legacy_cursor_cuts_over_at_the_next_local_midnight_without_gap_or_overlap():
    cursor = NS(bucket_zones=[], rolled_through=at(2026, 6, 30))
    with timezone.override(ZoneInfo("UTC")):
        record_zone(cursor, NS(timezone=KOLKATA))
    assert cursor.bucket_zones == [{"from": None, "zone": "UTC"},
                                   {"from": "2026-06-30T18:30:00+00:00", "zone": KOLKATA}]
    zones = segments(cursor)
    # A finalised UTC day keeps its bounds and its date.
    assert boundary_at_or_before(zones, at(2026, 6, 29, 12)) == at(2026, 6, 29)
    assert next_boundary(zones, at(2026, 6, 29)) == at(2026, 6, 30)
    assert label(zones, at(2026, 6, 29)).isoformat() == "2026-06-29"
    # The UTC day in progress ends at the cut-over; Kolkata days follow.
    walk, bucket = [], at(2026, 6, 30)
    while bucket < at(2026, 7, 2):
        end = next_boundary(zones, bucket)
        walk.append((bucket, end, label(zones, bucket).isoformat()))
        bucket = end
    assert walk == [
        (at(2026, 6, 30), at(2026, 6, 30, 18, 30), "2026-06-30"),
        (at(2026, 6, 30, 18, 30), at(2026, 7, 1, 18, 30), "2026-07-01"),
        (at(2026, 7, 1, 18, 30), at(2026, 7, 2, 18, 30), "2026-07-02"),
    ]


def test_zone_change_finishes_the_old_zone_until_the_new_zones_midnight():
    cursor = NS(bucket_zones=[{"from": None, "zone": KOLKATA}], rolled_through=at(2026, 7, 5, 18, 30))
    record_zone(cursor, NS(timezone=NEW_YORK))
    zones = segments(cursor)
    assert cursor.bucket_zones[-1] == {"from": "2026-07-06T04:00:00+00:00", "zone": NEW_YORK}
    assert next_boundary(zones, at(2026, 7, 5, 18, 30)) == at(2026, 7, 6, 4)
    assert next_boundary(zones, at(2026, 7, 6, 4)) == at(2026, 7, 7, 4)
    assert label(zones, at(2026, 7, 6, 4)).isoformat() == "2026-07-06"


def test_a_pending_cut_over_is_replaced_not_stacked():
    cursor = NS(bucket_zones=[{"from": None, "zone": KOLKATA}], rolled_through=at(2026, 7, 5, 18, 30))
    record_zone(cursor, NS(timezone=NEW_YORK))
    record_zone(cursor, NS(timezone="Europe/London"))
    assert [row["zone"] for row in cursor.bucket_zones] == [KOLKATA, "Europe/London"]
    assert record_zone(cursor, NS(timezone=KOLKATA)) is True
    assert cursor.bucket_zones == [{"from": None, "zone": KOLKATA}]
    assert record_zone(cursor, NS(timezone=KOLKATA)) is False


def test_planned_segments_never_write():
    cursor = NS(bucket_zones=[], rolled_through=None)
    assert planned_segments(cursor, NS(timezone=KOLKATA)) == [(None, KOLKATA)]
    assert cursor.bucket_zones == []
    assert planned_segments(None, NS(timezone=NEW_YORK)) == [(None, NEW_YORK)]


def _walk(zones, first, until):
    walk, bucket = [], boundary_at_or_before(zones, first)
    while bucket < until:
        end = next_boundary(zones, bucket)
        walk.append((bucket, end))
        bucket = end
    return walk


def _hours(walk):
    return [(end - start).total_seconds() / 3600 for start, end in walk]


def test_new_york_spring_forward_day_is_23_hours_with_no_gap_or_overlap():
    """line-operations-01-r3 F2: DST walk, 2026-03-08 in New York."""
    zones = [(None, NEW_YORK)]
    walk = _walk(zones, at(2026, 3, 7, 12), at(2026, 3, 10))
    assert walk[0][0] == at(2026, 3, 7, 5)
    assert all(prev[1] == nxt[0] for prev, nxt in zip(walk, walk[1:]))
    assert _hours(walk) == [24, 23, 24]
    assert [label(zones, start).isoformat() for start, _ in walk] == ["2026-03-07", "2026-03-08", "2026-03-09"]


def test_new_york_fall_back_day_is_25_hours_with_no_gap_or_overlap():
    zones = [(None, NEW_YORK)]
    walk = _walk(zones, at(2026, 10, 31, 12), at(2026, 11, 3))
    assert walk[0][0] == at(2026, 10, 31, 4)
    assert all(prev[1] == nxt[0] for prev, nxt in zip(walk, walk[1:]))
    assert _hours(walk) == [24, 25, 24]
    assert [label(zones, start).isoformat() for start, _ in walk] == ["2026-10-31", "2026-11-01", "2026-11-02"]


def test_west_moving_cut_over_puts_two_disjoint_buckets_on_one_local_date():
    """line-operations-01-r3 F2: legacy UTC -> Los Angeles; the reader must add these two, not overwrite."""
    cursor = NS(bucket_zones=[], rolled_through=at(2026, 7, 1))
    with timezone.override(ZoneInfo("UTC")):
        record_zone(cursor, NS(timezone="America/Los_Angeles"))
    zones = segments(cursor)
    walk = _walk(zones, at(2026, 7, 1), at(2026, 7, 2, 7))
    assert walk == [(at(2026, 7, 1), at(2026, 7, 1, 7)), (at(2026, 7, 1, 7), at(2026, 7, 2, 7))]
    assert {label(zones, start).isoformat() for start, _ in walk} == {"2026-07-01"}
