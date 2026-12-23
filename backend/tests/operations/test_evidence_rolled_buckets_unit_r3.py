"""line-operations-01-r3 F2/F3, database-free: how `_rolled_buckets` reads finalised revisions.

F2: two disjoint buckets that share a local date (a west-moving zone cut-over) add up.
F3: a revision whose start is not a bucket boundary of this cursor's zones (imported from another
deployment) is stored but not read; the re-derived local-day revisions cover the same photos.
r4 F2: nor is one whose end (``source_cutoff``) is not the grid's end for its start.
"""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest import mock

from apps.evidence import reports


def at(*parts):
    return datetime(*parts, tzinfo=UTC)


def _row(start, value, metric="created_count", revision=1, cutoff=None, evidence_type="issue"):
    return NS(bucket_start=start, dimension_key=f"evidence_type={evidence_type}", metric_key=metric, revision=revision,
              dimensions={"evidence_type": evidence_type}, value=Decimal(value),
              source_cutoff=cutoff or start + timedelta(days=1))


def _read(cursor, rows):
    queryset = mock.MagicMock()
    queryset.filter.return_value = queryset
    queryset.order_by.return_value = queryset
    queryset.__iter__.return_value = iter(rows)
    with mock.patch.object(reports.ReportMetricRollup, "objects", queryset):
        return reports._rolled_buckets(1, None, cursor)


def test_two_buckets_on_one_local_date_add_up():
    cursor = NS(rolled_through=at(2026, 7, 3, 7), bucket_zones=[
        {"from": None, "zone": "UTC"}, {"from": "2026-07-01T07:00:00+00:00", "zone": "America/Los_Angeles"}])
    buckets = _read(cursor, [_row(at(2026, 7, 1), 1, cutoff=at(2026, 7, 1, 7)), _row(at(2026, 7, 1, 7), 1),
                             _row(at(2026, 7, 2, 7), 4)])
    assert buckets == {(date(2026, 7, 1), "issue"): {"created_count": Decimal(2)},
                       (date(2026, 7, 2), "issue"): {"created_count": Decimal(4)}}


def test_only_the_latest_revision_of_a_bucket_is_read():
    cursor = NS(rolled_through=at(2026, 7, 3), bucket_zones=[{"from": None, "zone": "UTC"}])
    # The query orders by "-revision" inside each bucket, so the first row of a key is the latest.
    buckets = _read(cursor, [_row(at(2026, 7, 1), 5, revision=2), _row(at(2026, 7, 1), 3, revision=1)])
    assert buckets == {(date(2026, 7, 1), "issue"): {"created_count": Decimal(5)}}


def test_imported_revisions_off_this_cursors_grid_are_not_read():
    cursor = NS(rolled_through=at(2026, 7, 2, 18, 30), bucket_zones=[{"from": None, "zone": "Asia/Kolkata"}])
    rows = [_row(at(2026, 6, 28, 18, 30), 1), _row(at(2026, 6, 29), 2), _row(at(2026, 6, 29, 18, 30), 1)]
    buckets = _read(cursor, rows)
    assert buckets == {(date(2026, 6, 29), "issue"): {"created_count": Decimal(1)},
                       (date(2026, 6, 30), "issue"): {"created_count": Decimal(1)}}


def test_a_revision_whose_end_is_not_the_grids_end_is_not_read():
    """London 2026-03-29 (spring forward): a legacy UTC day starts on the grid but the local day ends at 23:00Z."""
    cursor = NS(rolled_through=at(2026, 3, 31, 23), bucket_zones=[{"from": None, "zone": "Europe/London"}])
    rows = [_row(at(2026, 3, 29), 1, evidence_type="return", cutoff=at(2026, 3, 30)),
            _row(at(2026, 3, 29, 23), 1, evidence_type="return", cutoff=at(2026, 3, 30, 23))]
    assert _read(cursor, rows) == {(date(2026, 3, 30), "return"): {"created_count": Decimal(1)}}
