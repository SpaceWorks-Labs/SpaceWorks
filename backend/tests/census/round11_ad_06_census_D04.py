"""Round 11, lane ``ad``, shape 5 (decision 760): persisted rows that are stamped or swept at ``now``.

A function either WRITES the clock (``resolved_at``, ``completed_at``, ``revoked_at``, ``expires_at = now + N``)
or SWEEPS rows whose stored instant is at/before ``now``. The REAL function runs in the New York scenario world
with the clock at ``end - 1us``, ``end`` and ``end + 1us`` (the next local midnight, never the UTC midnight);
the stamped value must equal the frozen instant exactly (no local-day derivation), a sweep must act strictly at
and after the stored instant, and rows of other tenants or already-spent rows never change. DATABASE_CASES.
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.ad_common_census_D04 import DAY, edges, freeze, register
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE


def export_job(world, status, expires_at, **extra):
    from apps.data_export.models import DataExportJob

    return DataExportJob.objects.create(makerspace=world.space, requested_by=world.actor, status=status,
                                        object_key="census/" + uuid4().hex, expires_at=expires_at, **extra)


def export_create(case, patch):
    world, (start, end) = seed_world(case.now), case.bounds
    for at in (start, end - EDGE):
        freeze(patch, at)
        yield (world.actor, world.space), {}, at + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS), \
            lambda job: job.expires_at


def export_claim(case, patch):
    from apps.data_export.models import DataExportJob

    world, (start, end) = seed_world(case.now), case.bounds
    job = export_job(world, DataExportJob.Status.PENDING, end + DAY)
    freeze(patch, end - EDGE)
    yield (job.pk,), {}, job.pk, lambda row: row.pk
    stored = DataExportJob.objects.get(pk=job.pk)
    assert stored.started_at == end - EDGE
    assert stored.deadline_at == end - EDGE + timedelta(seconds=settings.DATA_EXPORT_DEADLINE_SECONDS)
    assert stored.status == DataExportJob.Status.RUNNING


def export_fail(case, patch):
    from apps.data_export import services
    from apps.data_export.models import DataExportJob

    world, end = seed_world(case.now), case.bounds[1]
    job = export_job(world, DataExportJob.Status.RUNNING, end + DAY, download_issued_to=world.actor)
    patch.setattr(services.storage, "delete_object", lambda key: None)
    freeze(patch, end)
    # _fail_job returns whether it claimed the open job (True here: the RUNNING row was failed).
    yield (job, DataExportJob.FailureCode.INTERNAL_ERROR, "census"), {}, True, None
    stored = DataExportJob.objects.get(pk=job.pk)
    assert stored.completed_at == end and stored.status == DataExportJob.Status.FAILED
    assert stored.download_issued_to_id is None and stored.accounted_size_bytes == 0


def export_finalize(case, patch):
    from apps.data_export.models import DataExportJob

    world, (start, end) = seed_world(case.now), case.bounds
    job = export_job(world, DataExportJob.Status.RUNNING, end + DAY)
    freeze(patch, end - EDGE)
    manifest = {"snapshot_at": start.isoformat(), "row_counts": {}, "total_rows": 0}
    yield (job.pk, manifest, 10), {}, None, None
    stored = DataExportJob.objects.get(pk=job.pk)
    assert stored.completed_at == end - EDGE and stored.snapshot_at == start
    assert stored.status == DataExportJob.Status.AVAILABLE and stored.accounted_size_bytes == 10


def key_request_resolve(case, patch):
    from apps.apiclients.models import ApiKeyRequest

    world, end = seed_world(case.now), case.bounds[1]
    row = ApiKeyRequest.objects.create(makerspace=world.space, requester=world.actor, label="census")
    freeze(patch, end)
    yield (row, world.actor, ApiKeyRequest.Status.REJECTED), {}, None, None
    stored = ApiKeyRequest.objects.get(pk=row.pk)
    assert stored.resolved_at == end and stored.resolved_by_id == world.actor.pk
    assert stored.status == ApiKeyRequest.Status.REJECTED


def import_disabled(case, patch):
    from apps.admin_api.models import BulkImportJob
    from apps.operations.cloud_jobs.outcomes import TaskReportedFailure

    world, end = seed_world(case.now), case.bounds[1]
    job = BulkImportJob.objects.create(makerspace=world.space, actor=world.actor, mode=list(BulkImportJob.Mode)[0],
                                       status="running")
    done = BulkImportJob.objects.create(makerspace=world.space, actor=world.actor, mode=list(BulkImportJob.Mode)[0],
                                        status="completed")
    freeze(patch, end - EDGE)
    yield (job,), {}, TaskReportedFailure, None
    assert BulkImportJob.objects.get(pk=job.pk).completed_at == end - EDGE
    assert BulkImportJob.objects.get(pk=job.pk).status == "failed"
    assert BulkImportJob.objects.get(pk=done.pk).status == "completed"  # a finished job is never rewritten


def revoke_qr(case, patch):
    from apps.boxes.models import QrCode

    world, end = seed_world(case.now), case.bounds[1]
    qr = QrCode.objects.create(makerspace=world.space, target_type=QrCode.TargetType.BOX, target_id=1,
                               created_by=world.actor)
    freeze(patch, end)
    yield (world.actor, qr), {}, end, lambda row: row.revoked_at
    assert QrCode.objects.get(pk=qr.pk).status == QrCode.Status.REVOKED


def grant(world, start, end):
    from apps.accounts.models_pii_access import PlatformPiiAccessGrant

    return PlatformPiiAccessGrant.objects.create(actor=world.actor, makerspace=world.space,
                                                 reason="census access window", opened_at=start, expires_at=end)


def pii_sweep(case, patch):
    world, (start, end) = seed_world(case.now), case.bounds
    grant(world, start, end)
    for at, closed in zip(edges(case), (0, 1, 0), strict=True):
        yield (), {"actor": world.actor, "now": at}, closed, None


def pii_active(case, patch):
    from apps.accounts import pii_access

    patch.setattr(pii_access, "is_platform_superadmin", lambda viewer: True)
    world, (start, end) = seed_world(case.now), case.bounds
    row = grant(world, start, end)
    for at, listed in zip(edges(case), ([row.pk], [], []), strict=True):
        yield (world.actor,), {"now": at}, listed, lambda rows: [item.pk for item in rows]


def pii_open(case, patch):
    from apps.accounts.models_pii_access import WINDOW
    from apps.accounts.pii_access import PiiAccessAlreadyOpen

    world, (start, end) = seed_world(case.now), case.bounds
    patch.setattr("apps.accounts.pii_access._require_superadmin", lambda actor: None)
    grant(world, start, end)
    freeze(patch, end - EDGE)
    yield (world.actor, world.space, "census access window"), {}, PiiAccessAlreadyOpen, None
    freeze(patch, end)
    yield (world.actor, world.space, "census access window"), {}, end + WINDOW, lambda g: g.expires_at


def saved_exports(case, patch):
    from apps.accounts.saved_details.models import AccountSavedDetailsExportJob, SavedDetailsObjectCleanup

    world, end = seed_world(case.now), case.bounds[1]
    job = AccountSavedDetailsExportJob.objects.create(user=world.actor, object_key="census/" + uuid4().hex,
                                                      state="ready", expires_at=end)
    freeze(patch, end - EDGE)
    yield (), {}, None, None
    assert AccountSavedDetailsExportJob.objects.get(pk=job.pk).state == "ready"
    assert SavedDetailsObjectCleanup.objects.count() == 0
    freeze(patch, end)
    yield (), {}, None, None
    assert AccountSavedDetailsExportJob.objects.get(pk=job.pk).state == "expired"
    assert list(SavedDetailsObjectCleanup.objects.values_list("next_attempt_at", flat=True)) == [end]


TABLE = (
    ("data_export.services", "create_export_job", export_create),
    ("data_export.services", "_claim_job", export_claim),
    ("data_export.services", "_fail_job", export_fail),
    ("data_export.services", "_finalize_job", export_finalize),
    ("apiclients.key_request_decisions", "_resolve", key_request_resolve),
    ("admin_api.cloud_work", "_fail_disabled", import_disabled),
    ("boxes.services", "revoke_qr_code", revoke_qr),
    ("accounts.pii_access", "sweep_expired", pii_sweep),
    ("accounts.pii_access", "active_grants", pii_active),
    ("accounts.saved_details.lifecycle", "expire_exports", saved_exports),
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = register((("accounts.pii_access", "open_grant", pii_open),))
MOVED_DATABASE = set(MOVED_CASES)
