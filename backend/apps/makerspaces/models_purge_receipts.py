"""Deployment-local object deletion authority surviving whole-tenant purge."""

from django.db import models


class TenantPurgeObjectReceipt(models.Model):
    source_makerspace_id_snapshot = models.PositiveBigIntegerField()
    storage_endpoint = models.CharField(max_length=512, blank=True)
    bucket = models.CharField(max_length=255)
    object_key = models.CharField(max_length=1024)
    next_reconcile_at = models.DateTimeField(db_index=True)
    last_reconciled_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("bucket", "object_key"), name="tenant_purge_locator_idx"),
            models.Index(fields=("source_makerspace_id_snapshot",), name="tenant_purge_source_idx"),
        ]
