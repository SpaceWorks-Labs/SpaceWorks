"""Expiry releases byte debt only after deletion; receipts keep reconciling late writes.

Evidence metadata is retained. This never invokes abandoned-photo row cleanup and
does not change its deployment switch or tenant opt-in.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace, lock_makerspace_rows
from apps.audit.services import record
from .models import Makerspace
from .models_storage_reservations import StorageQuotaReservation as Reservation
from .purge_object_references import ObjectUseUnknown, held_objects
from .storage_reservation_uploads import FAILURE_BACKOFF_MINUTES, RECHECK_MINUTES, cleanup_upload
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)


def cleanup(reservation_id, *, now=None, cancel=False, held=None):
    found = Reservation.objects.get(pk=reservation_id)
    if found.object_key.startswith("adapter-artifacts/"):
        return cleanup_artifact(found, now=now)
    return cleanup_upload(reservation_id, now=now, cancel=cancel, held=held)


def _held_by_others(row_ids):
    """One question for all these receipts of purged spaces: it reads up to 47 columns, and such receipts never end."""
    rows = Reservation.objects.filter(pk__in=row_ids).values_list(
        "bucket", "staging_key", "final_bucket", "object_key", "final_key")
    files = {file for bucket, staged, final, key, other in rows for file in ((bucket, staged), (final, key), (final, other))}
    try:
        return held_objects(files) if files else set()
    except ObjectUseUnknown:
        return None  # each receipt asks for itself, gets no answer either and backs off


RECHECKS_PER_SWEEP = 100


def sweep(limit=None):
    """Release every expired upload that never became a file, then recheck a bounded number of receipts.

    An expired, unconverted upload still counts against its space's storage, so those are never left for a
    later run. An explicit ``limit`` caps the whole sweep.
    """
    from django.conf import settings
    from django.db.models import Exists, OuterRef, Q
    from apps.devices.models import AdapterArtifact
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    now = timezone.now()
    due = Reservation.objects.filter(expires_at__lte=now).filter(
        Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
    # Receipts on another endpoint keep custody and become eligible when that endpoint is restored.
    endpoint = settings.AWS_S3_ENDPOINT_URL or ""
    if due.exclude(storage_endpoint=endpoint).exists():
        logger.warning("storage_upload_reservations_await_original_endpoint")
    rows = due.filter(storage_endpoint=endpoint).order_by("released", "expires_at", "pk")
    # Exclude deferred domain owners BEFORE the bounded slice. Orphaned
    # artifacts remain recoverable even when a crashed claim left cleaning set.
    rows = rows.annotate(
        owned_artifact=Exists(AdapterArtifact.objects.filter(
            makerspace_id=OuterRef("makerspace_id"), object_key=OuterRef("object_key")).exclude(status="purged")),
        live_tenant=Exists(Makerspace.objects.filter(pk=OuterRef("makerspace_id"))),
    ).exclude(owned_artifact=True).exclude(
        Q(cleaning=True, next_attempt_at__isnull=True, live_tenant=True)
        & ~Q(object_key__startswith="adapter-artifacts/"))
    released = 0
    counts = {}
    found = rows.values_list("pk", "makerspace_id")
    if limit is None:
        work = [*found.filter(released=False), *found.filter(released=True)[:RECHECKS_PER_SWEEP]]
    else:
        work = found[:limit]
    work = list(work)
    living = set(Makerspace.objects.filter(pk__in={space_id for _row_id, space_id in work}).values_list("pk", flat=True))
    held = _held_by_others([row_id for row_id, space_id in work if space_id not in living])
    for row_id, space_id in work:
        try:
            if not Makerspace.objects.filter(pk=space_id).exists():
                # No tenant remains to admit a writer. The server-owned receipt
                # still owns exact-key deletion, retaining its original RLS id.
                from apps.tenant_rls.context import tenant_context
                with tenant_context(space_id, label="storage_upload_reservation_cleanup"):
                    released += _attempt(row_id, now, held=held)
                continue
            with fanout_tenant_write(space_id, operation="public_page_asset_cleanup", counts=counts) as admitted:
                if not admitted:
                    continue
                released += _attempt(row_id, now)
        except Exception as exc:
            note_failure("makerspaces.sweep", exc)
            logger.exception("storage_upload_reservation_cleanup_failed", extra={"reservation_id": row_id})
    return released


def _attempt(row_id, now, *, held=None):
    """One cleanup inside the caller's tenant context; a failed or skipped re-delete backs off."""
    try:
        done = cleanup(row_id, held=held)
    except Exception:
        _back_off(row_id, now)
        raise
    if not done:
        _back_off(row_id, now)
    return int(done)


def _back_off(row_id, now):
    from django.db.models import Q

    # Never touch a claim somebody else holds: its version and its lease are theirs.
    Reservation.objects.filter(
        Q(cleaning=False) | Q(next_attempt_at__lte=timezone.now())
        | Q(object_key__startswith="adapter-artifacts/"), pk=row_id,
    ).update(next_attempt_at=now + timedelta(minutes=FAILURE_BACKOFF_MINUTES))


def release_artifact_claim(artifact, receipt, version):
    """Caller still owns the object fence; never clear a replacement claim."""
    from apps.devices.models import AdapterArtifact
    from .storage_reservations import claimed_receipt
    with transaction.atomic():
        lock_makerspace_rows((artifact.makerspace_id,), role="write").first()
        pending = AdapterArtifact.objects.select_for_update().filter(pk=artifact.pk, status="pending").exists()
        row = claimed_receipt(receipt, version)
        if pending and row is not None and not row.converted and not row.released:
            row.cleaning = False
            row.save(update_fields=["cleaning"])


def cleanup_artifact(found, *, now=None):
    """An orphan receipt owns BOTH private keys and its exact unsettled charge."""
    from django.conf import settings
    from apps.devices.models import AdapterArtifact
    from apps.evidence import storage
    from apps.object_storage import delete_all_versions
    from . import storage_reservations as reservations
    from .limits_usage import release_storage_locked
    now = now or timezone.now()
    with reservations.object_operation(found.object_key, wait=False) as owned:
        if not owned:
            return False
        with transaction.atomic():
            space = lock_makerspace_rows((found.makerspace_id,), role="lock_only").first()
            if AdapterArtifact.objects.filter(makerspace_id=found.makerspace_id,
                    object_key=found.object_key).exclude(status="purged").exists():
                return False
            row = Reservation.objects.select_for_update().get(pk=found.pk)
            if row.released and row.expires_at > now:
                return False
            if row.storage_endpoint != (settings.AWS_S3_ENDPOINT_URL or ""):
                raise storage.StorageUnavailable("Upload storage identity has changed.")
            row.cleaning = True
            row.save(update_fields=["cleaning"])
            version = Reservation.objects.extra(select={"claim_version": "xmin::text"}).get(pk=row.pk).claim_version
        # No tenant row lock is held through provider I/O or absence proof.
        client = storage._client()
        for bucket, key in {(row.bucket, row.staging_key), (row.final_bucket, row.object_key),
                            (row.final_bucket, row.final_key)}:
            if not delete_all_versions(client, bucket=bucket, key=key).absence_confirmed:
                raise storage.StorageUnavailable("Upload deletion was not confirmed.")
        with transaction.atomic():
            space = lock_makerspace_rows((found.makerspace_id,), role="lock_only").first()
            claimed = reservations.claimed_receipt(row, version)
            if claimed is None:
                raise storage.StorageUnavailable("Upload deletion claim changed.")
            first = not claimed.released
            if first and claimed.converted and space is not None:
                release_storage_locked(space, claimed.size_bytes)
            claimed.released, claimed.cleaning = True, False
            claimed.expires_at, claimed.next_attempt_at = now + timedelta(minutes=RECHECK_MINUTES), None
            claimed.save(update_fields=["released", "cleaning", "expires_at", "next_attempt_at"])
            if first:
                record(None, "storage.upload_reservation_released", makerspace=space, target=space,
                       meta={"reserved_bytes": claimed.size_bytes, "converted": claimed.converted})
        return True


def purge_artifact(row, now):
    from apps.devices.models import AdapterArtifact
    from apps.devices.services_adapter_artifacts import due_artifacts, _delete_bytes, audit
    from . import storage_reservations as reservations
    from .limits_usage import release_storage_locked
    with reservations.object_operation(row.object_key, wait=False) as owned:
        if not owned:
            return 0
        with transaction.atomic():
            space = lock_makerspace(row.makerspace_id, role="lock_only")
            row = due_artifacts(now).select_for_update().filter(pk=row.pk).first()
            if row is None:
                return 0
            receipt, version = reservations.deletion_claim(space, row.object_key, row.size_bytes,
                                                          charged=False)
        _delete_bytes(row)
        with transaction.atomic():
            space = lock_makerspace(space.pk, role="lock_only")
            fresh = AdapterArtifact.objects.select_for_update().get(pk=row.pk)
            receipt = reservations.claimed_receipt(receipt, version)
            if (receipt is None or fresh.status != row.status or fresh.makerspace_id != space.pk
                    or fresh.object_key != row.object_key or fresh.size_bytes != row.size_bytes):
                return 0
            if receipt.converted and not receipt.released:
                release_storage_locked(space, receipt.size_bytes)
            receipt.released, receipt.cleaning = True, False
            receipt.save(update_fields=["released", "cleaning"])
            AdapterArtifact.objects.filter(pk=fresh.pk).update(status="purged", purged_at=now)
            audit.record(None, "devices.adapter_artifact_purged", makerspace=space, target=fresh.binding,
                         meta={"artifact_id": str(fresh.pk), "kind": fresh.kind})
            return 1
