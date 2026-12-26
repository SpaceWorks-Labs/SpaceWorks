"""line-operations-01-r2 F2 (decision 2082): evidence rollups count the space's local day.

PostgreSQL: the rollup tables carry append-only triggers.
"""
from datetime import UTC, date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.evidence.models import EvidencePhoto
from apps.evidence.reports import build_evidence_compliance
from apps.operations.models import ReportMetricRollup, ReportRollupCursor
from apps.operations.report_rollups import METRICS, _checksum, finalize_evidence_rollups
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


def at(*parts):
    return datetime(*parts, tzinfo=UTC)


def _photo(space, member, created_at, name, evidence_type=EvidencePhoto.EvidenceType.ISSUE):
    with patch("django.utils.timezone.now", return_value=created_at):  # evidence rows refuse a later UPDATE
        photo = EvidencePhoto.objects.create(
            makerspace=space, evidence_type=evidence_type,
            object_key=f"evidence/local-day/{name}.jpg", content_type="image/jpeg", size_bytes=10, uploaded_by=member,
        )
    assert photo.created_at == created_at
    return photo


def _space(slug, zone):
    space = make_space(slug)
    space.timezone = zone
    space.save(update_fields=["timezone"])
    return space


def _counts(space):
    return {row["period"]: row["created_count"] for row in build_evidence_compliance(space.id).records}


def test_kolkata_evening_utc_upload_counts_on_the_local_next_day(monkeypatch):
    space = _space("rollup-kolkata", "Asia/Kolkata")
    member = make_member("rollup-kolkata-staff", space)
    _photo(space, member, at(2026, 6, 30, 20), "late")  # 01:30 on 1 July in Kolkata
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 7, 3))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 7, 3))
    rows = ReportMetricRollup.objects.filter(makerspace=space, metric_key="created_count", value=1)
    assert [row.bucket_start for row in rows] == [at(2026, 6, 30, 18, 30)]
    cursor = ReportRollupCursor.objects.get(makerspace=space, source_module="evidence_uploads")
    assert cursor.bucket_zones == [{"from": None, "zone": "Asia/Kolkata"}]
    assert cursor.rolled_through == at(2026, 7, 2, 18, 30)
    assert _counts(space) == {date(2026, 7, 1): 1}


def test_legacy_utc_revisions_keep_their_day_and_the_switch_has_no_gap(monkeypatch):
    space = _space("rollup-cutover", "UTC")
    member = make_member("rollup-cutover-staff", space)
    _photo(space, member, at(2026, 6, 29, 12), "old")
    _photo(space, member, at(2026, 6, 30, 20), "cut")  # after the Kolkata cut-over (18:30 UTC)
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 6, 30, 1))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 6, 30))
    ReportRollupCursor.objects.filter(makerspace=space).update(bucket_zones=[])  # a cursor from before 2082
    before = list(ReportMetricRollup.objects.filter(makerspace=space).values_list("pk", "bucket_start", "value"))

    space.timezone = "Asia/Kolkata"
    space.save(update_fields=["timezone"])
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 7, 3))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 7, 3))

    cursor = ReportRollupCursor.objects.get(makerspace=space, source_module="evidence_uploads")
    assert cursor.bucket_zones == [{"from": None, "zone": "UTC"},
                                   {"from": "2026-06-30T18:30:00+00:00", "zone": "Asia/Kolkata"}]
    after = ReportMetricRollup.objects.filter(makerspace=space)
    assert all(after.filter(pk=pk, bucket_start=start, value=value).exists() for pk, start, value in before)
    starts = sorted({row.bucket_start for row in after.filter(metric_key="created_count")})
    assert starts == [at(2026, 6, 29), at(2026, 6, 30, 18, 30)]
    assert cursor.rolled_through == at(2026, 7, 2, 18, 30)
    assert _counts(space) == {date(2026, 6, 29): 1, date(2026, 7, 1): 1}


def test_west_moving_cut_over_adds_the_two_buckets_of_one_local_date(monkeypatch):
    """line-operations-01-r3 F2: legacy UTC -> Los Angeles gives [00:00Z, 07:00Z) and [07:00Z, +1d) on 1 July."""
    space = _space("rollup-west", "UTC")
    member = make_member("rollup-west-staff", space)
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 7, 1, 1))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 7, 1))
    ReportRollupCursor.objects.filter(makerspace=space).update(bucket_zones=[])  # a cursor from before 2082
    space.timezone = "America/Los_Angeles"
    space.save(update_fields=["timezone"])
    _photo(space, member, at(2026, 7, 1, 3), "old-zone")   # in the short UTC bucket
    _photo(space, member, at(2026, 7, 1, 12), "new-zone")  # in the first Los Angeles bucket
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 7, 3))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 7, 3))
        counts = _counts(space)
    starts = sorted(set(ReportMetricRollup.objects.filter(makerspace=space, metric_key="created_count")
                        .values_list("bucket_start", flat=True)))
    assert starts == [at(2026, 7, 1), at(2026, 7, 1, 7)]
    assert counts == {date(2026, 7, 1): 2}
    assert sum(counts.values()) == EvidencePhoto.objects.filter(makerspace=space).count()


def test_imported_utc_day_revisions_are_not_read_next_to_the_re_derived_local_days(monkeypatch):
    """line-operations-01-r3 F3: a tenant dump carries revisions but not the cursor's zone history."""
    from decimal import Decimal

    space = _space("rollup-imported", "Asia/Kolkata")
    member = make_member("rollup-imported-staff", space)
    _photo(space, member, at(2026, 6, 29, 4, 30), "morning")  # 10:00 on 29 June in Kolkata
    _photo(space, member, at(2026, 6, 29, 19, 30), "night")   # 01:00 on 30 June in Kolkata
    # What the source deployment finalised (UTC days) and the dump carried; the destination has no cursor.
    imported = ReportMetricRollup.objects.create(
        makerspace=space, source_module="evidence_uploads", report_key="evidence-compliance",
        metric_key="created_count", bucket_start=at(2026, 6, 29), grain=ReportMetricRollup.Grain.DAY,
        dimension_key="evidence_type=issue", dimensions={"evidence_type": "issue"}, value=Decimal(2),
        sample_count=2, revision=1, source_cutoff=at(2026, 6, 30), checksum="0" * 64)
    assert not ReportRollupCursor.objects.filter(makerspace=space).exists()
    before = list(ReportMetricRollup.objects.filter(makerspace=space).values_list("pk", "bucket_start", "value"))
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 7, 3))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 7, 3))
    after = ReportMetricRollup.objects.filter(makerspace=space)
    assert all(after.filter(pk=pk, bucket_start=start, value=value).exists() for pk, start, value in before)
    assert after.filter(pk=imported.pk).exists()
    counts = _counts(space)
    assert counts == {date(2026, 6, 29): 1, date(2026, 6, 30): 1}
    assert sum(counts.values()) == EvidencePhoto.objects.filter(makerspace=space).count()


def _imported(space, bucket_start, cutoff, evidence_type, metric="created_count", value=1, samples=1):
    """A revision the source deployment finalised over a UTC day and a tenant dump carried."""
    from decimal import Decimal

    dimensions = {"evidence_type": evidence_type}
    return ReportMetricRollup.objects.create(
        makerspace=space, source_module="evidence_uploads", report_key="evidence-compliance",
        metric_key=metric, bucket_start=bucket_start, grain=ReportMetricRollup.Grain.DAY,
        dimension_key=f"evidence_type={evidence_type}", dimensions=dimensions, value=Decimal(value),
        sample_count=samples, revision=1, source_cutoff=cutoff, checksum=_checksum(metric, dimensions, value, samples))


def _typed_counts(space):
    return {(row["period"], row["evidence_type"]): row["created_count"]
            for row in build_evidence_compliance(space.id).records}


def _snapshot(space):
    return list(ReportMetricRollup.objects.filter(makerspace=space)
                .values_list("pk", "bucket_start", "value", "source_cutoff", "revision"))


@pytest.mark.parametrize("with_imported", [True, False], ids=["imported-utc-days", "fresh-space"])
def test_a_first_finalisation_with_an_explicit_start_still_covers_every_earlier_day(monkeypatch, with_imported):
    """line-operations-01-r4 F1: ``backfill_report_rollups --start`` as a space's first finalisation."""
    space = _space(f"rollup-first-start-{int(with_imported)}", "Asia/Kolkata")
    member = make_member(f"rollup-first-start-staff-{int(with_imported)}", space)
    for day in (27, 28, 29):
        _photo(space, member, at(2026, 6, day, 4, 30), f"day-{day}")  # 10:00 local
    if with_imported:
        for day in (27, 28):
            _imported(space, at(2026, 6, day), at(2026, 6, day + 1), "issue")
    before = _snapshot(space)
    assert not ReportRollupCursor.objects.filter(makerspace=space).exists()
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 7, 3))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, start_at=at(2026, 6, 28, 18, 30), through=at(2026, 7, 1))
    after = ReportMetricRollup.objects.filter(makerspace=space)
    assert all(after.filter(pk=pk, bucket_start=start, value=value, source_cutoff=cutoff, revision=revision).exists()
               for pk, start, value, cutoff, revision in before)
    counts = _counts(space)
    assert counts == {date(2026, 6, 27): 1, date(2026, 6, 28): 1, date(2026, 6, 29): 1}
    assert sum(counts.values()) == EvidencePhoto.objects.filter(makerspace=space).count()


def test_a_legacy_utc_day_spanning_london_spring_forward_is_not_counted_twice(monkeypatch):
    """line-operations-01-r4 F2: legacy [03-29 00Z, 03-30 00Z) starts on London's grid but its day ends at 23:00Z."""
    space = _space("rollup-london-dst", "Europe/London")
    member = make_member("rollup-london-dst-staff", space)
    _photo(space, member, at(2026, 3, 29, 10), "issue")
    _photo(space, member, at(2026, 3, 29, 23, 30), "return", EvidencePhoto.EvidenceType.RETURN)  # 00:30 BST on 30 March
    legacy = {"created_count": 1, "attached_count": 0, "unattached_count": 1, "object_live_count": 1,
              "object_expired_count": 0, "metadata_retained_count": 1, "bytes": 10}
    assert set(legacy) == set(METRICS)
    for evidence_type in ("issue", "return"):
        for metric, value in legacy.items():
            _imported(space, at(2026, 3, 29), at(2026, 3, 30), evidence_type, metric, value)
    before = _snapshot(space)
    monkeypatch.setattr(timezone, "now", lambda: at(2026, 4, 3))
    with timezone.override(ZoneInfo("UTC")):
        finalize_evidence_rollups(space, through=at(2026, 4, 2))
    after = ReportMetricRollup.objects.filter(makerspace=space)
    assert all(after.filter(pk=pk, bucket_start=start, value=value, source_cutoff=cutoff, revision=revision).exists()
               for pk, start, value, cutoff, revision in before)
    # The re-derived issue values equal the legacy ones; the new bounds still append a revision.
    assert after.filter(bucket_start=at(2026, 3, 29), dimension_key="evidence_type=issue", revision=2,
                        source_cutoff=at(2026, 3, 29, 23)).count() == len(METRICS)
    counts = _typed_counts(space)
    assert counts == {(date(2026, 3, 29), "issue"): 1, (date(2026, 3, 30), "return"): 1}
    assert sum(counts.values()) == EvidencePhoto.objects.filter(makerspace=space).count()
