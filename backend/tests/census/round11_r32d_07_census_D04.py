"""Round 32 lane D shard 07 (decisions 627, 760, 1016): evidence retention, abandoned-upload cleanup and the compliance report (world of ``tests/evidence/test_abandoned_upload_cleanup.py``).

* ``abandoned_upload_cleanup.sweep_abandoned_evidence_uploads``  an unconsumed upload is swept only STRICTLY after ``created_at + 7 days`` (``created_at < now - days``, elapsed days); the photo is
  built at the right time under a frozen clock because evidence rows are immutable
* ``abandoned_upload_state.complete``  the permanent receipt is reserved at the call instant: ``next_reconcile_at = now + 360 min`` (elapsed), the photo row and its quota are gone
* ``reports._rolled_buckets``  a persisted day bucket counts only while ``bucket_start < rolled_through`` (a bucket AT the watermark is live data) and inside ``[start, end)`` of the range;
  no longer a D04 operation since decision 2082, so ``tests/evidence/test_report_bucket_boundaries_r2.py`` runs this proof
* ``retention_models.ReceiptQuerySet.reconcile_update``  stamps ``updated_at`` with the call instant unless the caller gives one; any non-scheduling field is refused
* ``finalization._recover_or_wait``  waits (sleeping) while the monotonic clock is below the deadline and refuses at the deadline (``>=``)
* ``tasks.cleanup_abandoned_evidence_uploads_task``  (no database) runs the receipt reconciler first, then the sweep, both with the same dry-run flag and batch; reads no clock
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key

SEVEN = timedelta(days=7)


def _storage(patch):
    from django.conf import settings
    from apps.evidence import storage
    for name, value in (("EVIDENCE_ABANDONED_UPLOAD_CLEANUP_ENABLED", True), ("EVIDENCE_ABANDONED_UPLOAD_RETENTION_DAYS", 7)):
        patch.setattr(settings, name, value, raising=False)
    deleted = []
    patch.setattr(storage, "object_size", lambda _key: None)
    patch.setattr(storage, "delete_object_strict", lambda object_key: deleted.append(object_key) or "absent_or_version_only")
    return deleted


def _aged_photo(patch, created):
    from tests.evidence.test_abandoned_upload_cleanup import photo, space
    freeze(patch, created)
    return photo(space("r32d-ev-" + uuid4().hex[:10]))


def sweep(case, patch):
    """The effective cutoff is the deployment accounting day start (the rollup fence, UTC) minus 7 days; ``created_at < cutoff`` is strict."""
    from datetime import UTC, datetime, time
    from apps.evidence.abandoned_upload_cleanup import sweep_abandoned_evidence_uploads
    from apps.evidence.models import EvidencePhoto
    day = datetime.combine(case.bounds[1].astimezone(UTC).date(), time(0), tzinfo=UTC)
    now = day + timedelta(hours=12)
    for created, swept in ((day - SEVEN - EDGE, True), (day - SEVEN, False), (day - SEVEN + EDGE, False)):
        _storage(patch)
        target = _aged_photo(patch, created)
        freeze(patch, now)
        summary = sweep_abandoned_evidence_uploads(now=now)
        assert (EvidencePhoto.objects.filter(pk=target.pk).exists()) is (not swept), (case.name, created, summary)


def complete(case, patch):
    from apps.evidence.abandoned_upload_cleanup import sweep_abandoned_evidence_uploads
    from apps.evidence.abandoned_upload_state import RECONCILE_INTERVAL
    from apps.evidence.models import EvidenceAbandonedUploadReceipt, EvidencePhoto
    created = case.bounds[1] - SEVEN - timedelta(days=1)
    for at in edges(case):
        deleted = _storage(patch)
        target = _aged_photo(patch, created)
        freeze(patch, at)
        summary = sweep_abandoned_evidence_uploads(now=at)
        assert summary["photos_deleted"] == 1 and not EvidencePhoto.objects.filter(pk=target.pk).exists() and deleted, (case.name, at, summary)
        receipt = EvidenceAbandonedUploadReceipt.objects.get(evidence_id_snapshot=target.pk)
        assert receipt.next_reconcile_at == at + RECONCILE_INTERVAL and receipt.last_reconciled_at is None, (case.name, at)


def _rollup(space, metric, bucket, cutoff):
    from apps.operations.models import ReportMetricRollup
    from apps.operations.report_rollups import REPORT_KEY, SOURCE_MODULE
    return ReportMetricRollup.objects.create(
        makerspace=space, source_module=SOURCE_MODULE, report_key=REPORT_KEY, metric_key=metric, bucket_start=bucket, grain="day", dimension_key="issue",
        dimensions={"evidence_type": "issue"}, value=Decimal(1), sample_count=1, revision=1, source_cutoff=cutoff, checksum="r32d")


def _metrics(buckets):
    return {metric for values in buckets.values() for metric in values}


def rolled(case, patch):
    from apps.evidence.reports import _rolled_buckets
    from apps.makerspaces.models import Makerspace
    from apps.operations.models import ReportRollupCursor
    from apps.operations.report_rollups import SOURCE_MODULE
    start, end = case.bounds
    from apps.operations.report_rollup_zones import next_boundary, segments
    space = Makerspace.objects.create(name="r32d-roll", slug="r32d-" + uuid4().hex[:10])
    edges_ = (("before_start", start - EDGE), ("at_start", start), ("last_in", end - EDGE), ("at_end", end))
    # Only revisions on the cursor's bucket grid, with the grid's end, are read (line-operations-01-r3 F3, r4 F2):
    # a zone cut at each edge makes it a bucket boundary without changing the zone.
    zones = [{"from": None, "zone": "UTC"}] + [{"from": at.isoformat(), "zone": "UTC"} for _, at in edges_]
    cursor = ReportRollupCursor.objects.create(makerspace=space, source_module=SOURCE_MODULE,
                                               rolled_through=end + timedelta(days=30), bucket_zones=zones)
    for name, at in edges_:
        _rollup(space, name, at, next_boundary(segments(cursor), at))
    got = _metrics(_rolled_buckets(space.pk, (start, end), cursor))
    assert got == {"at_start", "last_in"}, (case.name, got)
    cursor.rolled_through = end
    got = _metrics(_rolled_buckets(space.pk, None, cursor))
    assert got == {"before_start", "at_start", "last_in"}, (case.name, "a bucket AT the watermark is not rolled", got)
    assert _rolled_buckets(space.pk, None, None) == {}


def reconcile_update(case, patch):
    from apps.evidence.models import EvidenceAbandonedUploadReceipt
    from tests.evidence.test_abandoned_upload_cleanup import _receipt, space
    for at in edges(case):
        freeze(patch, at - timedelta(days=2))
        receipt = _receipt(space("r32d-rcpt-" + uuid4().hex[:8], opt_in=False), key="evidence/r32d/" + uuid4().hex)
        freeze(patch, at)
        rows = EvidenceAbandonedUploadReceipt.objects.filter(pk=receipt.pk)
        assert rows.reconcile_update(last_error="e") == 1
        assert EvidenceAbandonedUploadReceipt.objects.get(pk=receipt.pk).updated_at == at, (case.name, at)
        explicit = at + timedelta(hours=5)
        assert rows.reconcile_update(last_error="", updated_at=explicit) == 1
        assert EvidenceAbandonedUploadReceipt.objects.get(pk=receipt.pk).updated_at == explicit, (case.name, at)
        with pytest.raises(ValueError):
            rows.reconcile_update(object_key="x")


def recover_or_wait(case, patch):
    from apps.evidence import finalization
    from apps.evidence.models import EvidenceUploadFinalization
    from tests.evidence.test_abandoned_upload_cleanup import photo, space
    target = photo(space("r32d-fin-" + uuid4().hex[:10]))
    EvidenceUploadFinalization.objects.create(evidence=target, status="pending")
    patch.setattr(finalization, "_validated_or_none", lambda storage, object_key, max_bytes: None)
    limit = finalization.FINALIZATION_WAIT_SECONDS
    for readings, sleeps in (((limit - 0.001, limit), 1), ((limit,), 0), ((limit + 0.001,), 0)):
        ticks, napped = iter((0.0, *readings)), []
        patch.setattr(finalization, "time", NS(monotonic=lambda: next(ticks), sleep=napped.append))
        with pytest.raises(finalization.FinalizationInProgress):
            finalization._recover_or_wait(target, 1000)
        assert len(napped) == sleeps, (case.name, readings)


def cleanup_task(case, patch):
    from django.utils import timezone
    from apps.evidence import tasks
    clock, calls = [], []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    patch.setattr(tasks, "reconcile_receipts", lambda **kw: calls.append(("reconcile", kw)) or {"r": 1})
    patch.setattr(tasks, "sweep_abandoned_evidence_uploads", lambda **kw: calls.append(("sweep", kw)) or {"s": 2})
    assert tasks.cleanup_abandoned_evidence_uploads_task(dry_run=1, batch_size=9) == {"reconciliation": {"r": 1}, "cleanup": {"s": 2}}
    assert calls == [("reconcile", {"dry_run": True, "batch_size": 9}), ("sweep", {"dry_run": True, "batch_size": 9})] and clock == [], case.name


_E = "evidence."
CASES = {
    key(_E + "abandoned_upload_cleanup", "sweep_abandoned_evidence_uploads"): sweep,
    key(_E + "abandoned_upload_state", "complete"): complete,
    key(_E + "retention_models", "ReceiptQuerySet.reconcile_update"): reconcile_update,
    key(_E + "finalization", "_recover_or_wait"): recover_or_wait,
    key(_E + "tasks", "cleanup_abandoned_evidence_uploads_task"): cleanup_task,
}
DATABASE_CASES = set(CASES)
