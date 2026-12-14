import logging
from copy import copy

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.audit.services import record
from apps.makerspaces import limits
from apps.warranty.models import WarrantyDocument

logger = logging.getLogger(__name__)


@receiver(post_delete, sender=WarrantyDocument)
def delete_warranty_document_object(sender, instance, using, **kwargs):
    """Release attached storage exactly once, including on parent cascades."""
    from apps.warranty import storage
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import tenant_write

    if not instance.object_key:
        return
    space = instance.warranty.makerspace
    limits.free_storage(space, instance.size_bytes)
    deleted_row = copy(instance)

    def delete_after_commit(key):
        try:
            with tenant_write(space.pk):
                try:
                    deleted = storage.delete_object(key)
                except Exception:
                    logger.exception("warranty.document_delete_failed", extra={"makerspace_id": space.pk})
                    deleted = False
                if deleted is False:
                    audit_space = space if type(space).objects.filter(pk=space.pk).exists() else None
                    record(None, "warranty.document_delete_failed", makerspace=audit_space, target=deleted_row,
                           meta={"document_id": deleted_row.pk, "size_bytes": deleted_row.size_bytes,
                                 "object_key": key, "makerspace_id": space.pk}, using=using)
                    return
        except SourceMigrationGateClosed:
            logger.info("warranty_object_delete_skipped_closed_source_gate", extra={"makerspace_id": space.pk})

    transaction.on_commit(lambda key=instance.object_key: delete_after_commit(key), using=using)
