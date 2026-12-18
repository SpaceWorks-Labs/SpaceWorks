"""Temporary batch-file deletion (split out of photo_batch.py for the 300-line ceiling).

`photo_batch` re-imports both names so callers and tests keep patching `photo_batch.discard_file`.
"""
from django.utils import timezone


def consume_file(key):
    """Remove the temporary source before converting its debt into final bytes."""
    from django.conf import settings
    from apps.evidence import storage
    from apps.object_storage import delete_all_versions
    result = delete_all_versions(storage._client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=key)
    if not result.absence_confirmed:
        raise storage.StorageUnavailable("Upload deletion was not confirmed.")


def discard_file(key):
    """Keep a permanent, promptly retryable receipt when deletion fails."""
    from apps.makerspaces.models import StorageQuotaReservation
    from apps.makerspaces.storage_reservation_cleanup import cleanup
    receipt = StorageQuotaReservation.objects.filter(object_key=key).first()
    if receipt is None:  # pre-reservation batches retain their existing cleanup
        try:
            consume_file(key)
            return True
        except Exception:
            return False
    try:
        return cleanup(receipt.pk, cancel=True)
    except Exception:
        StorageQuotaReservation.objects.filter(pk=receipt.pk).update(expires_at=timezone.now())
        return False
