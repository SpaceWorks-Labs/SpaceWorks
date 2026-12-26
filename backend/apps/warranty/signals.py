import logging
from copy import copy

from django.db import transaction
from django.db.models.signals import post_delete, pre_delete
from django.dispatch import receiver
from rest_framework.exceptions import NotFound

from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from apps.core.makerspace_admission import archived_authority
from apps.makerspaces import limits
from apps.warranty.models import Warranty, WarrantyDocument

logger = logging.getLogger(__name__)


@receiver(pre_delete, sender=WarrantyDocument)
def lock_document_storage_owner(sender, instance, using, origin=None, **kwargs):
    if instance.object_key and instance.size_bytes:
        lock_makerspaces((instance.warranty.makerspace_id,), role="write", using=using, serialize=True)
    if getattr(origin, "model", type(origin)) is not WarrantyDocument:
        # A host's cascade deletes this row before its warranty. Lock the warranty first, as every other writer does.
        list(Warranty.objects.using(using).select_for_update().filter(pk=instance.warranty_id).values_list("pk"))


@receiver(post_delete, sender=WarrantyDocument)
def delete_warranty_document_object(sender, instance, using, **kwargs):
    """Release attached storage exactly once, including on parent cascades."""
    from apps.warranty import storage
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import tenant_write

    if not instance.object_key:
        return
    space = instance.warranty.makerspace
    if archived_authority(space.pk, using) == "purge":
        return  # The purge's durable object receipt owns post-commit deletion.
    deleted_row = copy(instance)

    def delete_after_commit(key):
        try:
            with tenant_write(space.pk):
                try:
                    deleted = storage.delete_object(key)
                    if deleted is True:
                        limits.free_storage(space, deleted_row.size_bytes)
                except Exception:
                    logger.exception("warranty.document_delete_failed", extra={"makerspace_id": space.pk})
                    deleted = False
                if deleted is not True:
                    audit_space = space
                    try:
                        lock_makerspaces((space.pk,), role="write", using=using)
                    except NotFound:  # gone, paused or archived: the platform's log keeps the receipt
                        audit_space = None
                    record(None, "warranty.document_delete_failed", makerspace=audit_space, target=deleted_row,
                           meta={"document_id": deleted_row.pk, "size_bytes": deleted_row.size_bytes,
                                 "object_key": key, "makerspace_id": space.pk}, using=using)
                    return
        except SourceMigrationGateClosed:
            logger.info("warranty_object_delete_skipped_closed_source_gate", extra={"makerspace_id": space.pk})

    transaction.on_commit(lambda key=instance.object_key: delete_after_commit(key), using=using, robust=True)
