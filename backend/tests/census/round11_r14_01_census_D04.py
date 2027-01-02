"""Round 14 shard 01 (decisions 760, 898): evidence retention - the heavy evidence world on ``liveness``.

An ``EvidencePhoto`` is immutable, so ``born`` creates it under a frozen clock at the boundary value. Object storage is a recorder (no bytes), the real database,
quota release, audit and fan-out gate run. Windows are ELAPSED durations (decision 898):

* ``sweep_evidence_retention``  a photo expires once ``created_at <= now - object_retention_days`` (inclusive); the oracle is the photo's own retention state (EXPIRED)
* ``preview_object_expiry``     the read-only twin counts it under the same predicate
* ``preview_abandoned_uploads`` an UNCONSUMED photo is a cleanup candidate strictly after ``now - max(retention, URL TTL + 1 s)`` (``created_at < cutoff``)
* ``reconcile_receipts``        a late-write receipt is re-deleted once ``next_reconcile_at <= now`` (inclusive)
"""
from datetime import timedelta
from unittest import mock

from django.conf import settings

from tests.census.round11_r14_world_census_D04 import born, clock_with, expired
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_PHOTO = "apps.evidence.models.EvidencePhoto"
_RETAINED = born(_PHOTO, "created_at", evidence_type="issue")
_UNCONSUMED = born(_PHOTO, "created_at", evidence_type="issue", consumption_state="unconsumed")


def _receipt(tenant, value):
    """The insert guard demands the receipt name a live UNCONSUMED photo of the same space and key, so the world builds that photo first."""
    from apps.evidence.models import EvidencePhoto
    from tests.census.round11_mk_world_census_D04 import fill
    photo = fill(EvidencePhoto, tenant.ctx, makerspace=tenant.space, evidence_type="issue", consumption_state="unconsumed")
    return born("apps.evidence.retention_models.EvidenceAbandonedUploadReceipt", "next_reconcile_at",
                source_makerspace_id_snapshot=tenant.space.pk, evidence_id_snapshot=photo.pk, object_key=photo.object_key)(tenant, value)


_RECEIPT = _receipt


def _days():
    return timedelta(days=settings.EVIDENCE_OBJECT_RETENTION_DAYS)


def _abandoned_age():
    return timedelta(seconds=max(settings.EVIDENCE_ABANDONED_UPLOAD_RETENTION_DAYS * 86400, settings.EVIDENCE_URL_TTL_SECONDS + 1))


def _storage():
    return (mock.patch("apps.evidence.storage.object_size", return_value=0),
            mock.patch("apps.evidence.storage.delete_object_strict", return_value="deleted"))


def _sweep(invoke, tenant, at, row):
    size, delete = _storage()
    with size, delete:
        invoke(now=at)
    return {row.pk} if expired(row) else set()


def _preview(invoke, tenant, at, row):
    found = invoke(tenant.space, limit=10, as_of=at)["object_candidates"]
    return {row.pk} if found == 1 else set()


def _abandoned(invoke, tenant, at, row):
    found = invoke(tenant.space, limit=10, as_of=at)["abandoned_upload_candidates"]
    return {row.pk} if found == 1 else set()


def _receipts(invoke, tenant, at, row):
    size, delete = _storage()
    with size, delete:
        invoke(now=at)
    from apps.evidence.models import EvidenceAbandonedUploadReceipt as Receipt
    return set() if Receipt.objects.get(pk=row.pk).last_reconciled_at is None else {row.pk}


_E, _R, _A = "evidence.services_retention", "evidence.retention_policy", "evidence.abandoned_upload_reconciliation"
_CLOCK = clock_with(EVIDENCE_OBJECT_EXPIRY_ENABLED=True)
CASES = {
    key(_E, "sweep_evidence_retention"): liveness(key(_E, "sweep_evidence_retention"), ((_RETAINED, "due_lte", _days),), _sweep,
                                                  scoped=False, per_probe=True, clock=_CLOCK),
    key(_R, "preview_object_expiry"): liveness(key(_R, "preview_object_expiry"), ((_RETAINED, "due_lte", _days),), _preview),
    key(_R, "preview_abandoned_uploads"): liveness(key(_R, "preview_abandoned_uploads"), ((_UNCONSUMED, "due_lt", _abandoned_age),), _abandoned),
    key(_A, "reconcile_receipts"): liveness(key(_A, "reconcile_receipts"), ((_RECEIPT, "due_lte", ZERO),), _receipts, scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
