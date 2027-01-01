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
from apps.procurement.models import ToBuyItem, ToBuyReceipt

logger = logging.getLogger(__name__)


@receiver(pre_delete, sender=ToBuyReceipt)
def lock_receipt_storage_owner(sender, instance, using, **kwargs):
    if instance.object_key and instance.size_bytes:
        lock_makerspaces((instance.to_buy_item.makerspace_id,), role="write", using=using, serialize=True)
    # A cascade from the item deletes receipts first: take the item before any receipt, as the routes do.
    ToBuyItem.objects.using(using).select_for_update().filter(pk=instance.to_buy_item_id).values_list("pk").first()


@receiver(post_delete, sender=ToBuyReceipt)
def delete_to_buy_receipt_object(sender, instance, using, **kwargs):
    """Release attached storage exactly once, including on parent cascades."""
    from apps.procurement import storage
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import tenant_write

    if not instance.object_key:
        return
    space = instance.to_buy_item.makerspace
    if archived_authority(space.pk, using) == "purge":
        return  # The purge's durable object receipt owns post-commit deletion.
    deleted_row = copy(instance)

    def delete_after_commit(key):
        try:
            with tenant_write(space.pk):
                size = deleted_row.size_bytes
                try:
                    if size is None:
                        size = storage.object_size(key)
                    deleted = storage.delete_object(key)
                    if deleted is True:
                        limits.free_storage(space, size)
                except Exception:
                    logger.exception("procurement.receipt_delete_failed", extra={"makerspace_id": space.pk})
                    deleted = False
                if deleted is not True:
                    audit_space = space
                    try:
                        lock_makerspaces((space.pk,), role="write", using=using)
                    except NotFound:  # gone, paused or archived: the platform's log keeps the receipt
                        audit_space = None
                    record(None, "procurement.receipt_delete_failed", makerspace=audit_space, target=deleted_row,
                           meta={"receipt_id": deleted_row.pk, "size_bytes": size, "object_key": key,
                                 "makerspace_id": space.pk}, using=using)
        except SourceMigrationGateClosed:
            logger.info("procurement_object_delete_skipped_closed_source_gate", extra={"makerspace_id": space.pk})

    transaction.on_commit(lambda key=instance.object_key: delete_after_commit(key), using=using, robust=True)
