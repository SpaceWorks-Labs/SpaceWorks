"""Time boundaries for private object eligibility and pending cleanup."""
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.db import transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def evidence_cutoff(invoke, case, patch):
    from apps.evidence.models import EvidencePhoto
    from apps.evidence.retention_policy import effective_retention_days

    world, end = seed_world(case.now), case.bounds[1]
    days = effective_retention_days(world.space.pk)
    uploaded_at = end - timedelta(days=days)
    freeze(patch, uploaded_at)
    photo = EvidencePhoto.objects.create(makerspace=world.space, uploaded_by=world.actor, evidence_type="issue",
                                         object_key=f"evidence/{uuid4().hex}")
    assert photo.created_at == uploaded_at
    with transaction.atomic():
        assert invoke(photo.pk, now=end - EDGE) is None
        for at in (end, end + EDGE):
            eligible, policy, cutoff = invoke(photo.pk, now=at)
            assert (eligible.pk, policy, cutoff) == (photo.pk, days, uploaded_at + (at - end))


def pending_assets(invoke, case, patch):
    from apps.events.models import Event
    from apps.events.models_website import EventPage, EventPageAsset
    from apps.makerspaces.website_asset_journal import Cleanup

    world, end = seed_world(case.now), case.bounds[1]
    event = Event.objects.create(makerspace=world.space, title="Page", starts_at=end, ends_at=end + timedelta(hours=1))
    page = EventPage.objects.create(makerspace=world.space, event=event)
    pending = Cleanup.objects.create(owner_kind="event", owner_id=world.space.pk, page_id=page.pk,
                                     object_key=f"staging/{uuid4().hex}", due_at=end, size_bytes=1, storage_accounted=False)
    asset = EventPageAsset.objects.create(page=page, object_key=f"proof/{uuid4().hex}", size_bytes=1, alt_text="Proof")
    Cleanup.objects.create(owner_kind="event", owner_id=world.space.pk, page_id=page.pk,
                           object_key=asset.object_key, due_at=end + timedelta(days=1), size_bytes=1, storage_accounted=False)
    for at, expected in ((end - EDGE, 1), (end, 0), (end + EDGE, 0)):
        freeze(patch, at)
        assert invoke(page) == expected
        assert invoke(page, exclude_ids=(pending.pk,)) == 0


def download_target(invoke, case, patch):
    from apps.backup.models import BackupArchive
    from apps.data_export.models import DataExportJob

    world, end = seed_world(case.now), case.bounds[1]
    token, wrong = "test-only-valid-token", "test-only-invalid-token"
    credentials = {"expires_at": end + timedelta(days=1), "download_token_expires_at": end,
                   "download_token_digest": sha256(token.encode()).hexdigest(), "status": "available"}
    archive = BackupArchive.objects.create(makerspace=world.space, scope="makerspace",
                                          object_key=f"backup/{uuid4().hex}", **credentials)
    export = DataExportJob.objects.create(makerspace=world.space, requested_by=world.actor, fidelity="REDACTED",
                                          object_key=f"data-exports/{uuid4().hex}", **credentials)
    for name, key_name, row in (("backup-archive-download", "archive_id", archive),
                                ("data-export-download", "job_id", export)):
        for at, target in ((end - EDGE, world.space.pk), (end, None), (end + EDGE, None)):
            freeze(patch, at)
            assert invoke(name, {key_name: row.pk, "token": token}) == target
            assert invoke(name, {key_name: row.pk, "token": wrong}) is None
            assert invoke(name, {key_name: uuid4(), "token": token}) is None


def purge_receipt_stamps(invoke, case, patch):
    from django.conf import settings

    from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt

    world, end = seed_world(case.now), case.bounds[1]
    for index, at in enumerate((end - EDGE, end, end + EDGE)):
        freeze(patch, at)
        private, public = f"proof/private/{index}", f"proof/public/{index}"
        assert invoke(world.space.pk, [private, private], [public]) == 3
        rows = TenantPurgeObjectReceipt.objects.filter(source_makerspace_id_snapshot=world.space.pk, next_reconcile_at=at)
        assert set(rows.values_list("bucket", "object_key", "created_at")) == {
            (settings.AWS_STORAGE_BUCKET_NAME, private, at),
            (settings.PUBLIC_IMAGE_BUCKET, public, at),
            (settings.PUBLIC_IMAGE_BUCKET, f"staging/{public}", at),
        }


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("evidence.retention_policy", "lock_eligible_object", evidence_cutoff),
        ("makerspaces.website_asset_journal", "pending_count", pending_assets),
        ("tenant_migration.http_tenant_downloads", "download_target", download_target),
        ("makerspaces.purge_object_receipts", "record_purge_object_receipts", purge_receipt_stamps),
    )
}
DATABASE_CASES = set(CASES)
