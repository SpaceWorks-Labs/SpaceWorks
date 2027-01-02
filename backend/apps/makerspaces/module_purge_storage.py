"""Object-storage collection, deletion and quota release for `module_purge` (split out).

Keys are collected under the purge's makerspace lock and deleted after commit,
best-effort. Re-exported from ``module_purge``; import them from there.
"""

import logging

from django.conf import settings

from apps.object_storage import delete_all_versions

logger = logging.getLogger("apps.makerspaces.module_purge")
ASKED_AT_ONCE = 100  # files per question whether another row names them; few, so that the answer is fresh at the delete


def _collect_private_keys(makerspace, plan):
    from apps.backup.models import RestoreRollbackObject

    keys, seen = [], set()

    def add(key):
        if key and key not in seen:
            seen.add(key)
            keys.append(key)

    if plan.private_keys is not None:
        plan.private_keys(makerspace, add)
    for key in RestoreRollbackObject.objects.filter(
        makerspace=makerspace,
        module_key=plan.key,
        bucket_kind=RestoreRollbackObject.BucketKind.PRIVATE,
    ).exclude(copy_key="").values_list("copy_key", flat=True):
        add(key)
    return keys


def _collect_public_keys(makerspace, plan):
    from apps.backup.models import RestoreRollbackObject

    keys = list(plan.public_image_keys(makerspace)) if plan.public_image_keys is not None else []
    keys.extend(
        RestoreRollbackObject.objects.filter(
            makerspace=makerspace,
            module_key=plan.key,
            bucket_kind=RestoreRollbackObject.BucketKind.PUBLIC_IMAGE,
        ).exclude(copy_key="").values_list("copy_key", flat=True)
    )
    return [key for key in dict.fromkeys(keys) if key]


def _record_file_receipts(private_keys, public_keys):
    """In the transaction of the purge: the hourly clean-up finishes whatever the deletes after the commit do not reach.
    It asks about other spaces too, and leaves a file to the last row that names it."""
    from .purge_object_receipts import record_released_files

    record_released_files(*(key for key in private_keys  # an adapter artifact has a receipt of its own already
                            if not key.startswith(("adapter-artifacts/", "staging/adapter-artifacts/"))))
    record_released_files(*public_keys, public=True)


def _delete_private_keys(keys):
    """Best-effort delete of private objects; returns the keys the bucket confirmed gone.

    Right before the files of a batch go, the rows of every space are asked. A file that one of them still names stays,
    and so do its bytes: whoever lets go of it last deletes it. Without an answer nothing of the batch is deleted either.

    The return value is what lets the caller release storage quota for those keys only.
    A client that cannot even be constructed confirms nothing, so nothing is freed.
    """
    if not keys:
        return set()
    from apps.evidence import storage

    try:
        client = storage._client()
    except Exception:
        logger.exception("module_purge_storage_client_failed", extra={"keys": len(keys)})
        return set()
    deleted = set()
    from .models_storage_reservations import StorageQuotaReservation
    from .purge_object_references import held_objects
    from .storage_reservation_cleanup import cleanup
    keys = list(keys)
    held = set()  # one question per batch: it reads up to 30 tables, some without an index
    for place, key in enumerate(keys):
        if place % ASKED_AT_ONCE == 0:
            batch = {(settings.AWS_STORAGE_BUCKET_NAME, name) for name in keys[place:place + ASKED_AT_ONCE]}
            try:
                held = held_objects(batch)
            except Exception:
                logger.exception("module_purge_private_use_unknown", extra={"keys": len(batch)})
                held = batch
        try:
            if key.startswith(("adapter-artifacts/", "staging/adapter-artifacts/")):
                # The durable artifact receipt settles only after BOTH keys are
                # confirmed absent. A failed purge remains retryable by cleanup.
                if key.startswith("adapter-artifacts/"):
                    receipt = StorageQuotaReservation.objects.filter(object_key=key).first()
                    if receipt is not None and cleanup(receipt.pk):
                        deleted.update((key, receipt.staging_key))
                continue
            if (settings.AWS_STORAGE_BUCKET_NAME, key) in held:
                continue
            delete_all_versions(
                client, bucket=settings.AWS_STORAGE_BUCKET_NAME, key=key
            )
        except Exception:
            logger.exception("module_purge_storage_delete_failed: %s", key)
        else:
            deleted.add(key)
    if deleted:
        from apps.backup.models import RestoreRollbackObject

        RestoreRollbackObject.objects.filter(copy_key__in=deleted).delete()
    return deleted


def _collect_private_key_sizes(makerspace, plan):
    from apps.backup.models import RestoreRollbackObject

    sizes = plan.private_key_sizes(makerspace) if plan.private_key_sizes is not None else {}
    sizes.update({
        key: size for key, size in RestoreRollbackObject.objects.filter(
            makerspace=makerspace,
            module_key=plan.key,
            bucket_kind=RestoreRollbackObject.BucketKind.PRIVATE,
        ).exclude(copy_key="").values_list("copy_key", "size_bytes")
    })
    return sizes


def _free_private_storage(makerspace, sizes, deleted_keys):
    """Release charged bytes for private objects that were confirmed deleted."""
    if not sizes or not deleted_keys:
        return
    from .models_page_cleanup import PublicPageObjectCleanup
    # The deletion callback may already have completed before this legacy path.
    # Both pending and completed page receipts own their quota release exactly once.
    journaled = set(PublicPageObjectCleanup.objects.filter(
        owner_kind__in=("makerspace", "event"), owner_id=makerspace.pk, object_key__in=deleted_keys,
    ).values_list("object_key", flat=True))
    freed = sum(
        size for key, size in sizes.items() if size and key in deleted_keys
        and key not in journaled
        and not key.startswith("adapter-artifacts/")  # The retained receipt owns release.
        # Artwork upload reservations cover the staging object too. A failed
        # staging deletion cannot grant the tenant that reserved budget back.
        and (not key.startswith(("events/certificate-artwork/", "events/certificate-library/"))
             or f"staging/{key}" in deleted_keys)
    )
    if not freed:
        return
    from apps.makerspaces import limits

    try:
        limits.free_storage(makerspace, freed)
    except Exception:
        logger.exception("module_purge_private_accounting_failed", extra={"bytes": freed})


def _delete_public_images_and_free_storage(makerspace, keys):
    if not keys:
        return
    from apps.inventory import public_image_storage
    from .purge_object_references import held_objects

    # Freeing first when a best-effort delete silently failed makes the counter
    # permanently wrong in the direction that grants free storage.
    held = set()
    for place, key in enumerate(keys):
        if place % ASKED_AT_ONCE == 0:  # as in `_delete_private_keys`
            batch = {(settings.PUBLIC_IMAGE_BUCKET, name) for name in keys[place:place + ASKED_AT_ONCE]}
            try:
                held = held_objects(batch)
            except Exception:
                logger.exception("module_purge_public_use_unknown", extra={"keys": len(batch)})
                held = batch
        if (settings.PUBLIC_IMAGE_BUCKET, key) in held:
            continue
        public_image_storage.release_public_image(makerspace, key)
        from apps.backup.models import RestoreRollbackObject

        RestoreRollbackObject.objects.filter(copy_key=key).delete()
