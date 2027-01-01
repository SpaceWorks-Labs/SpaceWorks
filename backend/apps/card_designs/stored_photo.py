"""A server-made card photo written with no row lock: claim the key, write, then settle it with the row."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace

from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_receipts import DONE, claim_apart, record_released_files

from .images import normalise


def claim_key(key):
    """Before writing `key`: the released-file sweep owns it until a row does. An older claim of the same key is
    pushed out first (this waits for a sweep that holds it), so it cannot delete the bytes written now."""
    TenantPurgeObjectReceipt.objects.filter(bucket=settings.AWS_STORAGE_BUCKET_NAME, object_key=key).update(
        next_reconcile_at=timezone.now() + timedelta(minutes=5))
    record_released_files(key)


def claim_space_key(makerspace_id, key):
    """`claim_key` under the space's row lock, so a space that closed meanwhile gets no claim and no file. Call it
    with no row lock held."""
    with transaction.atomic():
        lock_makerspace(makerspace_id, role="write", no_key=True)
        claim_key(key)


def claim_new_key(key):
    """`claim_key` for a caller that is inside a transaction already: the file is still cleaned up when that
    transaction is undone. For a key never used before; `keep_photo` settles it."""
    claim_apart(key)


def store_new_photo(data, key, makerspace_id):
    """-> (key, png). Call it outside every transaction: if no row names the key, the released-file sweep
    deletes it (crash, refusal or a changed card)."""
    from .storage import put_bytes
    png = normalise(data, max_edge=1200, keep_alpha=False)[0]
    claim_space_key(makerspace_id, key)
    put_bytes(key, png, "image/png")
    return key, png


def keep_photo(key):
    """In the transaction that names the key on a row: the claim is settled, and the key is never taken again."""
    TenantPurgeObjectReceipt.objects.filter(
        bucket=settings.AWS_STORAGE_BUCKET_NAME, object_key=key).update(next_reconcile_at=DONE)
