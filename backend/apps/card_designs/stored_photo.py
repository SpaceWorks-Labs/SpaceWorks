"""A server-made card photo written with no row lock: claim the key, write, then settle it with the row."""
from contextlib import closing
from datetime import timedelta

import psycopg2
from django.conf import settings
from django.db import connections, router
from django.utils import timezone

from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_receipts import DONE, NO_SPACE, record_released_files

from .images import normalise


def claim_key(key):
    """Before writing `key`: the released-file sweep owns it until a row does. An older claim of the same key is
    pushed out first (this waits for a sweep that holds it), so it cannot delete the bytes written now."""
    TenantPurgeObjectReceipt.objects.filter(bucket=settings.AWS_STORAGE_BUCKET_NAME, object_key=key).update(
        next_reconcile_at=timezone.now() + timedelta(minutes=5))
    record_released_files(key)


def claim_new_key(key):
    """`claim_key` for a caller that is inside a transaction already: committed on a connection of its own, so the
    file is still cleaned up when that transaction is undone. For a key never used before; `keep_photo` settles it."""
    alias, now = router.db_for_write(TenantPurgeObjectReceipt), timezone.now()
    table = connections[alias].ops.quote_name(TenantPurgeObjectReceipt._meta.db_table)
    with closing(psycopg2.connect(**connections[alias].get_connection_params())) as own:
        own.autocommit = True
        with own.cursor() as cursor:
            cursor.execute(f"""INSERT INTO {table} (source_makerspace_id_snapshot, storage_endpoint, bucket,
                object_key, next_reconcile_at, created_at) VALUES (%s, %s, %s, %s, %s, %s)""",
                           [NO_SPACE, settings.AWS_S3_ENDPOINT_URL or "", settings.AWS_STORAGE_BUCKET_NAME, key,
                            now + timedelta(hours=1), now])


def store_new_photo(data, key):
    """-> (key, png). Call it outside every transaction: if no row names the key, the released-file sweep
    deletes it (crash, refusal or a changed card)."""
    from .storage import put_bytes
    png = normalise(data, max_edge=1200, keep_alpha=False)[0]
    claim_key(key)
    put_bytes(key, png, "image/png")
    return key, png


def keep_photo(key):
    """In the transaction that names the key on a row: the claim is settled, and the key is never taken again."""
    TenantPurgeObjectReceipt.objects.filter(
        bucket=settings.AWS_STORAGE_BUCKET_NAME, object_key=key).update(next_reconcile_at=DONE)
