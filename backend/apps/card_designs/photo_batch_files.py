"""Temporary batch-file deletion (split out of photo_batch.py for the 300-line ceiling).

`photo_batch` re-imports both names so callers and tests keep patching `photo_batch.discard_file`.
"""
import logging

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspace_rows
from apps.tenant_migration.gate_errors import SourceMigrationGateError

from .models_cutout import CardPhotoBatchItem

logger = logging.getLogger(__name__)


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
    from apps.makerspaces.storage_reservation_uploads import due_at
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
        try:
            due_at(receipt, timezone.now())
        except Exception:  # the space takes no writes now (it is being moved): the receipt's own date still ends it
            logger.warning("photo_batch_receipt_kept_its_date", extra={"reservation_id": receipt.pk}, exc_info=True)
        return False


def hold_space(space_id):
    """The space, admitted for writing. An archived one too: the people on its photos are owed their deletion."""
    list(lock_makerspace_rows((space_id,), role="write", no_key=True, archived_cleanup=(space_id,)))


def forget_file(space_id, item_pk, key):
    """The store has deleted this file, so its item stops naming it. Call it with no lock held, after the store.

    A space that takes no writes now (it is paused or being moved) keeps the name: `purge_expired_batches`, which may
    write in a paused one, deletes the file once more, which is harmless, and clears the name then."""
    try:
        with transaction.atomic():
            hold_space(space_id)
            CardPhotoBatchItem.objects.filter(pk=item_pk, file_key=key).update(file_key="")
    except (NotFound, SourceMigrationGateError):
        logger.info("photo_batch_item_kept_its_file_name", extra={"item_id": item_pk})
