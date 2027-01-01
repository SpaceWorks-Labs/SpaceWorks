"""Expired or cancelled upload cleanup: claim, delete with no row lock held, record under the lock.

A claim is `cleaning` with its lease in `next_attempt_at`, so a crashed worker's receipt is retried after the
lease. A domain deletion claim (`storage_reservations.deletion_claim`) has no lease and is never taken over.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows
from apps.audit.services import record
from .models import Makerspace
from .models_storage_reservations import StorageQuotaReservation as Reservation
from .purge_object_receipts import still_stored
from .purge_object_references import held_objects

# Owner decision O2 (line-spaces-03-r2): receipts re-check every 360 minutes; a failed or
# skipped re-delete backs off for 720 minutes in `next_attempt_at`.
RECHECK_MINUTES = 360
FAILURE_BACKOFF_MINUTES = 720


def cleanup_upload(reservation_id, *, now=None, cancel=False, held=None):
    """Claim in a short transaction, delete with no row lock held, then record the result under the lock.

    ``held``: the sweep's one answer for all receipts of purged spaces. It is enough for a recheck that finds nothing stored.
    """
    from apps.evidence import storage
    from apps.object_storage import delete_all_versions

    now = now or timezone.now()
    claim = _claim_upload(reservation_id, now=now, cancel=cancel, held=held)
    if claim is None:
        return False
    row, version, keys = claim
    try:
        client = storage._client()
        if held is not None and row.released:
            # Somebody can have put a file and its row back after that answer, as a space restore does. Where nothing is
            # stored nothing is deleted, so an upload that lands right now is safe.
            keys = {file for file in keys if still_stored(client, *file)}
            keys = keys - held_objects(keys) if keys else keys
        for bucket, key in sorted(keys):
            if not delete_all_versions(client, bucket=bucket, key=key).absence_confirmed:
                raise storage.StorageUnavailable("Upload deletion was not confirmed.")
        _finish_upload(row, version, now)
    except Exception:
        _end_lease(row, version, now)
        raise
    return True


def _lock_space(space_id, *, nowait=False):
    """The space, admitted for writing, because the clean-up writes its rows and audit log. An archived space is still
    cleaned. A purged one has no row left to admit: only its receipt goes on, and the answer is None."""
    role = "write" if Makerspace.objects.filter(pk=space_id).exists() else "lock_only"
    return lock_makerspace_rows((space_id,), role=role, no_key=True, nowait=nowait, archived_cleanup=(space_id,)).first()


@transaction.atomic
def _claim_upload(reservation_id, *, now, cancel, held=None):
    from django.conf import settings
    from apps.evidence import storage
    from apps.evidence.models import EvidencePhoto, EvidenceObjectRetentionState, EvidenceUploadFinalization

    found = Reservation.objects.get(pk=reservation_id)
    # The sweeper retries busy fences, tenants and evidence rows on a later pass.
    space = _lock_space(found.makerspace_id, nowait=True)
    photo = EvidencePhoto.objects.select_for_update(nowait=True).filter(object_key=found.object_key).first()
    finalization = None
    if photo is not None:
        finalization = EvidenceUploadFinalization.objects.select_for_update(nowait=True).filter(evidence=photo).first()
        retention = EvidenceObjectRetentionState.objects.select_for_update(nowait=True).filter(evidence=photo).first()
        if retention is not None and retention.status in {"cleaning", "expiring"}:
            return None
    row = Reservation.objects.select_for_update().get(pk=reservation_id)
    lease_over = row.next_attempt_at is not None and row.next_attempt_at <= now
    if row.cleaning and space is not None and not lease_over:
        return None  # Another worker or a domain deletion owns provider I/O and its retry debt.
    if cancel and not row.object_key.startswith(f"card-photo-batches/{row.makerspace_id}/"):
        raise ValueError("Only server-owned batch photos may be cancelled before expiry.")
    if row.expires_at > now and not cancel:
        return None
    if row.storage_endpoint != (settings.AWS_S3_ENDPOINT_URL or ""):
        raise storage.StorageUnavailable("Upload storage identity has changed.")
    if finalization and finalization.status == "promoting":
        lease = timedelta(seconds=max(settings.EVIDENCE_URL_TTL_SECONDS, 60))
        if finalization.updated_at > now - lease:
            return None  # A live promoter still owns these bytes.
        if row.converted or photo.consumption_state == "consumed":
            return None
        finalization.status, finalization.claim_token = "pending", None
        finalization.save(update_fields=["status", "claim_token", "updated_at"])
    # A converted attachment owns its final bytes. Only its staging key is disposable.
    keys = {(row.bucket, row.staging_key)}
    if not row.converted or space is None:
        if photo is not None and photo.consumption_state == "consumed":
            return None  # Fail closed on inconsistent legacy/domain state.
        keys.update([(row.final_bucket, row.object_key), (row.final_bucket, row.final_key)])
    if space is None:
        # The space was purged. Its receipt still names files that somebody else may use: a person's picture, for example,
        # keeps the key of the space it was uploaded through. Those stay; the next recheck asks again.
        # A first delete always takes bytes, so it never uses the older answer for the whole sweep.
        keys -= held if held is not None and row.released else held_objects(keys)
    if photo is not None and not row.converted:
        # Committed before any byte is deleted. Same photo -> finalization -> retention lock order as
        # attachment; the retained sidecar fences a crashed promoter's late completion and every later
        # attach, independently of cleanup opt-ins.
        EvidenceObjectRetentionState.objects.get_or_create(evidence=photo, defaults={
            "status": "expired", "object_expired_at": now, "expired_size_bytes": 0,
        })
    row.cleaning, row.next_attempt_at = True, now + timedelta(minutes=FAILURE_BACKOFF_MINUTES)
    row.save(update_fields=["cleaning", "next_attempt_at"])
    version = Reservation.objects.extra(select={"claim_version": "xmin::text"}).get(pk=row.pk).claim_version
    return row, version, keys


@transaction.atomic
def _finish_upload(receipt, version, now):
    from apps.evidence import storage
    from .storage_reservations import claimed_receipt

    space = _lock_space(receipt.makerspace_id)
    row = claimed_receipt(receipt, version)
    if row is None:
        raise storage.StorageUnavailable("Upload deletion claim changed.")
    first = not row.released
    row.released, row.cleaning, row.proven_address = True, False, ""
    # Keep reconciling: a request accepted just before expiry can finish late.
    row.expires_at, row.next_attempt_at = now + timedelta(minutes=RECHECK_MINUTES), None
    row.save(update_fields=["released", "cleaning", "proven_address", "expires_at", "next_attempt_at"])
    if first:
        record(None, "storage.upload_reservation_released", makerspace=space, target=space,
               meta={"reserved_bytes": row.size_bytes, "converted": row.converted})


@transaction.atomic
def _end_lease(receipt, version, now):
    """A failed deletion can be retried at once; the claim stays, so the upload cannot be attached."""
    from .storage_reservations import claimed_receipt

    _lock_space(receipt.makerspace_id)
    row = claimed_receipt(receipt, version)
    if row is not None:
        row.next_attempt_at = now
        row.save(update_fields=["next_attempt_at"])


@transaction.atomic
def due_at(receipt, when):
    """The next sweep takes this receipt: its file was not wanted and could not be deleted."""
    _lock_space(receipt.makerspace_id)
    Reservation.objects.filter(pk=receipt.pk).update(expires_at=when)
