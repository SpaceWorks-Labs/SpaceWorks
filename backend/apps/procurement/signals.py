import logging
from copy import copy

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.audit.services import record
from apps.makerspaces import limits
from apps.procurement.models import ToBuyReceipt

logger = logging.getLogger(__name__)


@receiver(post_delete, sender=ToBuyReceipt)
def delete_to_buy_receipt_object(sender, instance, using, **kwargs):
    """Release attached storage exactly once, including on parent cascades."""
    from apps.procurement import storage
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import tenant_write

    if not instance.object_key:
        return
    space = instance.to_buy_item.makerspace
    limits.free_storage(space, instance.size_bytes)
    deleted_row = copy(instance)

    def delete_after_commit(key):
        try:
            with tenant_write(space.pk):
                size = deleted_row.size_bytes
                try:
                    if size is None:
                        size = storage.object_size(key)
                        limits.free_storage(space, size)
                    deleted = storage.delete_object(key)
                except Exception:
                    logger.exception("procurement.receipt_delete_failed", extra={"makerspace_id": space.pk})
                    deleted = False
                if deleted is False:
                    audit_space = space if type(space).objects.filter(pk=space.pk).exists() else None
                    record(None, "procurement.receipt_delete_failed", makerspace=audit_space, target=deleted_row,
                           meta={"receipt_id": deleted_row.pk, "size_bytes": size, "object_key": key,
                                 "makerspace_id": space.pk}, using=using)
        except SourceMigrationGateClosed:
            logger.info("procurement_object_delete_skipped_closed_source_gate", extra={"makerspace_id": space.pk})

    transaction.on_commit(lambda key=instance.object_key: delete_after_commit(key), using=using)
