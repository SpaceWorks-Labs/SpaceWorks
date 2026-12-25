"""Reconcile the exact storage keys retained by committed tenant purges."""

from datetime import timedelta
import logging

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.backup.models import DeploymentRecoveryState
from apps.evidence import storage
from apps.object_storage import delete_all_versions
from apps.storage_capabilities.budget import raise_if_fenced
from .models_purge_receipts import TenantPurgeObjectReceipt
from .purge_object_references import ObjectUseUnknown, held_objects
from .models_storage_reservations import StorageQuotaReservation

logger = logging.getLogger(__name__)


def _one_purge_at_a_time():
    """Two purges of spaces that share a file would each still see the other's row, and nobody would delete the file.
    The second waits here for the commit of the first, so it is the last to name the file."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ["tenant-purge-object-receipts"])


def record_purge_object_receipts(makerspace_id, private_keys, public_keys):
    """Call it when the space's own rows are gone: a file that a row still names is somebody else's.

    `ObjectUseUnknown` undoes the purge: without the answer it could neither delete nor keep the files rightly.
    """
    _one_purge_at_a_time()
    endpoint = settings.AWS_S3_ENDPOINT_URL or ""
    locators = {(endpoint, settings.AWS_STORAGE_BUCKET_NAME, key) for key in private_keys}
    for key in public_keys:
        locators.add((endpoint, settings.PUBLIC_IMAGE_BUCKET, key))
        locators.add((endpoint, settings.PUBLIC_IMAGE_BUCKET, f"staging/{key}"))
    for row in StorageQuotaReservation.objects.filter(makerspace_id=makerspace_id).iterator():
        locators.update({
            (row.storage_endpoint, row.bucket, row.staging_key),
            (row.storage_endpoint, row.final_bucket, row.object_key),
            (row.storage_endpoint, row.final_bucket, row.final_key),
        })
    held = held_objects({(bucket, key) for _endpoint, bucket, key in locators})
    locators = {row for row in locators if row[1:] not in held}
    now = timezone.now()
    TenantPurgeObjectReceipt.objects.bulk_create([
        TenantPurgeObjectReceipt(
            source_makerspace_id_snapshot=makerspace_id, storage_endpoint=endpoint,
            bucket=bucket, object_key=key, next_reconcile_at=now,
        )
        for endpoint, bucket, key in sorted(locators)
    ])
    return len(locators)


def reconcile_purge_objects(*, makerspace_id=None, now=None, limit=100):
    now = now or timezone.now()
    if not DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL).exists():
        return 0
    due = TenantPurgeObjectReceipt.objects.filter(next_reconcile_at__lte=now)
    if makerspace_id is not None:
        due = due.filter(source_makerspace_id_snapshot=makerspace_id)
    batch = list(due.order_by("next_reconcile_at", "pk").values_list("pk", "bucket", "object_key")[:limit])
    try:
        # One question for the whole batch: it reads up to 30 tables, some without an index, and receipts never end.
        held = held_objects({(bucket, key) for _pk, bucket, key in batch})
        return sum(_reconcile_one(pk, now, held=(bucket, key) in held) for pk, bucket, key in batch)
    except ObjectUseUnknown:
        logger.exception("tenant_purge_object_use_unknown")  # The receipts stay due, so the next run asks again.
        return 0


@transaction.atomic
def _reconcile_one(pk, now, *, held):
    row = TenantPurgeObjectReceipt.objects.select_for_update(skip_locked=True).filter(
        pk=pk, next_reconcile_at__lte=now,
    ).first()
    if row is None:
        return False
    # The first delete takes real bytes, so ask again right before it. Afterwards the batch answer is enough: the file is
    # gone, keys are random and an import never takes a key with a receipt.
    if held or row.last_reconciled_at is None and held_objects({(row.bucket, row.object_key)}):
        # A living row names this file, whatever the receipt says. Ask again later: that row may go.
        logger.warning("tenant_purge_object_still_named", extra={"receipt_id": row.pk})
        row.next_reconcile_at = now + timedelta(hours=6)
        row.save(update_fields=["next_reconcile_at"])
        return False
    try:
        if row.storage_endpoint != (settings.AWS_S3_ENDPOINT_URL or ""):
            raise storage.StorageUnavailable("Purge receipt storage endpoint has changed.")
        client = storage._client()
        try:
            if not delete_all_versions(client, bucket=row.bucket, key=row.object_key).absence_confirmed:
                raise storage.StorageUnavailable("Purge object absence was not confirmed.")
        finally:
            client.close()
    except Exception as exc:
        raise_if_fenced(exc)
        logger.warning("tenant_purge_object_reconcile_failed",
                       extra={"receipt_id": row.pk, "error_type": type(exc).__name__})
        row.next_reconcile_at = now + timedelta(minutes=60)
        row.save(update_fields=["next_reconcile_at"])
        return False
    row.next_reconcile_at = now + timedelta(hours=6)
    row.last_reconciled_at = now
    row.save(update_fields=["next_reconcile_at", "last_reconciled_at"])
    return True
