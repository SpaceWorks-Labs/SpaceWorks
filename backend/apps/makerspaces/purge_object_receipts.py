"""Reconcile the exact storage keys retained by committed tenant purges, and single files whose last row went."""

from datetime import datetime, timedelta, timezone as datetime_timezone
from contextlib import closing, contextmanager
import logging
import time

from botocore.exceptions import ClientError
from django.conf import settings
from django.db import DatabaseError, connection, connections, router, transaction
from django.db.models import Case, Value, When
from django.utils import timezone
import psycopg2

from apps.backup.models import DeploymentRecoveryState
from apps.evidence import storage
from apps.inventory.public_image_promotion import is_missing_object
from apps.object_storage import delete_all_versions, deletion_contract
from apps.operations.cloud_jobs import bounded
from apps.storage_capabilities.budget import raise_if_fenced
from apps.storage_capabilities.deletion import exact_versions, version_pages
from .models_purge_receipts import TenantPurgeObjectReceipt
from .purge_object_references import ObjectUseUnknown, held_objects
from .models_storage_reservations import StorageQuotaReservation

logger = logging.getLogger(__name__)
# The space number of a receipt for single files. It is done once its file is gone; those of a purged space never are.
NO_SPACE = 0
# When a done receipt is due again: never. A trigger (migration 0167) refuses every DELETE and lets only the two times change.
DONE = datetime(9999, 1, 1, tzinfo=datetime_timezone.utc)
BATCH = 100
# How long the hourly run may go on. With 100 receipts an hour, a deleted picture waited for days after a large purge.
RUN_SECONDS = 300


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


def record_released_files(*keys, public=False):
    """Call it in the transaction that takes the last row naming a person's picture (servability-r4 L1).

    The caller still deletes the file after its commit and gives the quota back. If storage refuses that, nothing
    else would remember the file, so the hourly sweep tries again until it is gone. The few minutes let the caller go first.
    """
    bucket = settings.PUBLIC_IMAGE_BUCKET if public else settings.AWS_STORAGE_BUCKET_NAME
    due = timezone.now() + timedelta(minutes=5)
    TenantPurgeObjectReceipt.objects.bulk_create([
        TenantPurgeObjectReceipt(source_makerspace_id_snapshot=NO_SPACE, storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "",
                                 bucket=bucket, object_key=key, next_reconcile_at=due)
        for key in sorted({key for key in keys if key})
    ])


def claim_apart(key, *, public=False):
    """Give `key` to the sweep from inside a transaction that may be undone: committed on a connection of its own.
    The sweep keeps a file that a row names."""
    alias, now = router.db_for_write(TenantPurgeObjectReceipt), timezone.now()
    table = connections[alias].ops.quote_name(TenantPurgeObjectReceipt._meta.db_table)
    bucket = settings.PUBLIC_IMAGE_BUCKET if public else settings.AWS_STORAGE_BUCKET_NAME
    with closing(psycopg2.connect(**connections[alias].get_connection_params())) as own:
        own.autocommit = True
        with own.cursor() as cursor:
            cursor.execute(f"""INSERT INTO {table} (source_makerspace_id_snapshot, storage_endpoint, bucket,
                object_key, next_reconcile_at, created_at) VALUES (%s, %s, %s, %s, %s, %s)""",
                           [NO_SPACE, settings.AWS_S3_ENDPOINT_URL or "", bucket, key, now + timedelta(hours=1), now])


@contextmanager
def swept_if_refused(key, *, public=False):
    """`key` is stored already: if what follows refuses or fails, the released-file sweep gets the file."""
    try:
        yield
    except Exception:
        try:
            claim_apart(key, public=public)
        except Exception:  # noqa: BLE001 -- the refusal is the answer; a lost claim leaves one stray file
            logger.exception("released_file_claim_failed", extra={"object_key": key})
        raise


def was_released(object_key, *, public=False):
    """Whether the sweep may still delete this key. A picture may not take it again: its new row and the delete would race."""
    bucket = settings.PUBLIC_IMAGE_BUCKET if public else settings.AWS_STORAGE_BUCKET_NAME
    return TenantPurgeObjectReceipt.objects.filter(bucket=bucket, object_key=object_key).exists()


def reconcile_purge_objects(*, makerspace_id=None, now=None, limit=None):
    """The hourly run goes on in batches until nothing is due or RUN_SECONDS are over. A call for one space (in the request
    that purged it), with a `limit`, or in a chunk of the free profile (which has its own few seconds) does one batch."""
    now = now or timezone.now()
    due = TenantPurgeObjectReceipt.objects.filter(next_reconcile_at__lte=now)
    if makerspace_id is not None:
        due = due.filter(source_makerspace_id_snapshot=makerspace_id)
    one_batch = makerspace_id is not None or limit is not None or bounded.active()
    ends, size = time.monotonic() + RUN_SECONDS, limit or BATCH
    count, skip, more = 0, set(), True
    # Asked for every batch: a restore of the server can start during the run.
    while more and DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL).exists():
        batch = _most_urgent(due, skip=skip, size=size)
        done, more = _reconcile_batch(batch, now, ends=None if one_batch else ends)
        count += len(done)
        skip |= {pk for pk, _bucket, _key in batch} - done  # some of them stay due, and must not come again in this run
        more = more and not one_batch and len(batch) == size
    return count


def _most_urgent(due, *, skip, size):
    """First the files of people, then the files of purged spaces that were never deleted, then rechecks."""
    urgency = Case(When(source_makerspace_id_snapshot=NO_SPACE, then=Value(0)),
                   When(last_reconciled_at__isnull=True, then=Value(1)), default=Value(2))
    rows = due.exclude(pk__in=skip).order_by(urgency, "next_reconcile_at", "pk")
    return list(rows.values_list("pk", "bucket", "object_key")[:size])


def _reconcile_batch(batch, now, *, ends):
    """The receipts whose file is gone, and whether the run may go on."""
    done = set()
    try:
        # One question for the whole batch: it reads up to 30 tables, some without an index, and receipts never end.
        held = held_objects({(bucket, key) for _pk, bucket, key in batch})
    except ObjectUseUnknown:
        logger.exception("tenant_purge_object_use_unknown")  # The receipts stay due, so the next run asks again.
        return done, False
    for pk, bucket, key in batch:
        if ends is not None and time.monotonic() >= ends:
            return done, False
        try:
            if _reconcile_one(pk, now, held=(bucket, key) in held):
                done.add(pk)
        except ObjectUseUnknown:
            logger.exception("tenant_purge_object_use_unknown")
            return done, False
        except Exception as exc:  # noqa: BLE001 -- the oldest receipt comes first in every run, so it must not stop the rest
            raise_if_fenced(exc)
            logger.exception("tenant_purge_object_receipt_failed", extra={"receipt_id": pk})
            _try_later(pk, now)
    return done, True


def _try_later(pk, now):
    try:
        with transaction.atomic():
            TenantPurgeObjectReceipt.objects.filter(pk=pk).update(next_reconcile_at=now + timedelta(minutes=60))
    except DatabaseError:
        logger.exception("tenant_purge_object_receipt_stays_due", extra={"receipt_id": pk})


def still_stored(client, bucket, key):
    """Whether a file that was deleted before has bytes or old versions. An unclear answer raises, so nothing is deleted."""
    try:
        client.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as exc:
        if not is_missing_object(exc):
            raise
    if deletion_contract(client, bucket):
        return False  # a bucket that never kept versions
    return any(exact_versions(page, key) for page in version_pages(client, bucket=bucket, prefix=key))


def _keep(row, now):
    """A living row names this file, whatever the receipt says. Ask again later: that row may go."""
    logger.warning("tenant_purge_object_still_named", extra={"receipt_id": row.pk})
    row.next_reconcile_at = now + timedelta(hours=6)
    row.save(update_fields=["next_reconcile_at"])
    return False


@transaction.atomic
def _reconcile_one(pk, now, *, held):
    row = TenantPurgeObjectReceipt.objects.select_for_update(skip_locked=True).filter(
        pk=pk, next_reconcile_at__lte=now,
    ).first()
    if row is None:
        return False
    # The batch answer can be minutes old, so ask again right before real bytes go. A first delete always takes bytes. A
    # repeat only does when somebody put the file back, as a space restore does: it commits its rows before it uploads,
    # so whoever sees the bytes also sees the row. With nothing stored a repeat deletes nothing, so nobody is asked.
    repeat, file = row.last_reconciled_at is not None, {(row.bucket, row.object_key)}
    if held or not repeat and held_objects(file):
        return _keep(row, now)
    try:
        if row.storage_endpoint != (settings.AWS_S3_ENDPOINT_URL or ""):
            raise storage.StorageUnavailable("Purge receipt storage endpoint has changed.")
        client = storage._client()
        try:
            stored = not repeat or still_stored(client, row.bucket, row.object_key)
            if repeat and stored and held_objects(file):
                return _keep(row, now)
            if stored:
                if not delete_all_versions(client, bucket=row.bucket, key=row.object_key).absence_confirmed:
                    raise storage.StorageUnavailable("Purge object absence was not confirmed.")
        finally:
            client.close()
    except ObjectUseUnknown:
        raise  # not a storage failure: the receipt stays due as it is
    except Exception as exc:
        raise_if_fenced(exc)
        logger.warning("tenant_purge_object_reconcile_failed",
                       extra={"receipt_id": row.pk, "error_type": type(exc).__name__})
        row.next_reconcile_at = now + timedelta(minutes=60)
        row.save(update_fields=["next_reconcile_at"])
        return False
    row.next_reconcile_at = DONE if row.source_makerspace_id_snapshot == NO_SPACE else now + timedelta(hours=6)
    row.last_reconciled_at = now
    row.save(update_fields=["next_reconcile_at", "last_reconciled_at"])
    return True
