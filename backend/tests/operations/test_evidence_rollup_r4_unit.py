"""line-operations-01-r4, database-free: where a first finalisation starts (F1) and when a revision is appended (F2)."""
from datetime import UTC, datetime
from types import SimpleNamespace as NS
from unittest import mock

from apps.operations import report_rollups


def at(*parts):
    return datetime(*parts, tzinfo=UTC)


KOLKATA = [{"from": None, "zone": "Asia/Kolkata"}]


def _start(cursor, requested, earliest):
    photos = mock.MagicMock()
    photos.filter.return_value.order_by.return_value.values_list.return_value.first.return_value = earliest
    with mock.patch.object(report_rollups.EvidencePhoto, "objects", photos):
        return report_rollups._rollup_start(NS(), cursor, at(2026, 6, 30, 18, 30), requested)


def test_a_first_finalisation_with_an_explicit_start_starts_at_the_first_photo():
    cursor = NS(rolled_through=None, bucket_zones=KOLKATA)
    # Earliest photo 10:00 on 27 June in Kolkata; requested start is 29 June's local midnight.
    assert _start(cursor, at(2026, 6, 28, 18, 30), at(2026, 6, 27, 4, 30)) == at(2026, 6, 26, 18, 30)


def test_a_first_finalisation_without_photos_keeps_the_requested_start():
    cursor = NS(rolled_through=None, bucket_zones=KOLKATA)
    assert _start(cursor, at(2026, 6, 28, 18, 30), None) == at(2026, 6, 28, 18, 30)


def test_an_explicit_start_keeps_its_meaning_once_the_cursor_has_a_watermark():
    cursor = NS(rolled_through=at(2026, 6, 29, 18, 30), bucket_zones=KOLKATA)
    assert _start(cursor, at(2026, 6, 28, 18, 30), at(2026, 6, 1, 4, 30)) == at(2026, 6, 28, 18, 30)


def _append(previous, cutoff):
    rollups = mock.MagicMock()
    rollups.filter.return_value.order_by.return_value.first.return_value = previous
    with mock.patch.object(report_rollups.ReportMetricRollup, "objects", rollups), \
            mock.patch.object(report_rollups.audit, "record"):
        changed = report_rollups._append_revision(
            NS(), "created_count", at(2026, 3, 29), cutoff, "evidence_type=issue", {"evidence_type": "issue"},
            1, 1, "c" * 64, None)
    return changed, rollups.create


def test_an_equal_value_over_other_bounds_appends_a_revision():
    # An imported legacy UTC day [03-29 00Z, 03-30 00Z) re-derived as London's [03-29 00Z, 03-29 23Z).
    changed, create = _append(NS(checksum="c" * 64, source_cutoff=at(2026, 3, 30), revision=1), at(2026, 3, 29, 23))
    assert changed == 1
    assert create.call_args.kwargs["revision"] == 2
    assert create.call_args.kwargs["source_cutoff"] == at(2026, 3, 29, 23)


def test_an_equal_value_over_the_same_bounds_appends_nothing():
    changed, create = _append(NS(checksum="c" * 64, source_cutoff=at(2026, 3, 29, 23), revision=1), at(2026, 3, 29, 23))
    assert changed == 0
    create.assert_not_called()


# L1: a zone change while the watermark sits exactly on a cut keeps the cut, so the finalised bucket that
# ends there is still read (its source_cutoff is still next_boundary of its start).
CUT = at(2026, 6, 30, 18, 30)  # UTC -> Kolkata cut-over; the run that day finalised [06-30 00Z, CUT)


def _cut_cursor():
    return NS(rolled_through=CUT, bucket_zones=[{"from": None, "zone": "UTC"},
                                                {"from": CUT.isoformat(), "zone": "Asia/Kolkata"}])


def _read_short_bucket(cursor):
    from datetime import date
    from decimal import Decimal

    from apps.evidence import reports

    row = NS(bucket_start=at(2026, 6, 30), dimension_key="evidence_type=issue", metric_key="created_count",
             revision=1, dimensions={"evidence_type": "issue"}, value=Decimal(1), source_cutoff=CUT)
    queryset = mock.MagicMock()
    queryset.filter.return_value = queryset
    queryset.order_by.return_value = queryset
    queryset.__iter__.return_value = iter([row])
    with mock.patch.object(reports.ReportMetricRollup, "objects", queryset):
        assert reports._rolled_buckets(1, None, cursor) == {(date(2026, 6, 30), "issue"): {"created_count": Decimal(1)}}


def _froms(cursor):
    froms = [row["from"] for row in cursor.bucket_zones]
    assert len(froms) == len(set(froms))
    return froms


def test_a_second_zone_change_on_the_cut_keeps_the_cut():
    from apps.operations.report_rollup_zones import next_boundary, planned_segments, record_zone, segments

    space = NS(timezone="America/Los_Angeles")
    cursor = _cut_cursor()
    assert planned_segments(cursor, space) == [(None, "UTC"), (CUT, "America/Los_Angeles")]
    assert record_zone(cursor, space) is True
    assert cursor.bucket_zones == [{"from": None, "zone": "UTC"},
                                   {"from": CUT.isoformat(), "zone": "America/Los_Angeles"}]
    _froms(cursor)
    zones = segments(cursor)
    assert next_boundary(zones, at(2026, 6, 30)) == CUT
    assert next_boundary(zones, CUT) == at(2026, 7, 1, 7)  # the new zone's next midnight
    _read_short_bucket(cursor)


def test_a_change_back_to_the_original_zone_on_the_cut_keeps_the_cut():
    from apps.operations.report_rollup_zones import next_boundary, planned_segments, record_zone, segments

    space = NS(timezone="UTC")
    cursor = _cut_cursor()
    assert planned_segments(cursor, space) == [(None, "UTC"), (CUT, "UTC")]
    record_zone(cursor, space)
    assert _froms(cursor) == [None, CUT.isoformat()]
    zones = segments(cursor)
    assert next_boundary(zones, at(2026, 6, 30)) == CUT
    assert next_boundary(zones, CUT) == at(2026, 7, 1)
    _read_short_bucket(cursor)
    assert record_zone(cursor, space) is False  # stable once recorded
