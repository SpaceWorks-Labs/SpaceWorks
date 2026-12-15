import uuid

from django.conf import settings
from django.db import models


class ReportExportJob(models.Model):
    """Short-lived, deployment-local render requested by one staff account."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # NULL represents a deployment aggregate. Tenant exports always name their source.
    makerspace = models.ForeignKey("makerspaces.Makerspace", null=True, on_delete=models.CASCADE, related_name="+")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    report_key = models.CharField(max_length=80)
    parameters = models.JSONField(default=dict)
    object_key = models.CharField(max_length=255, unique=True)
    status = models.CharField(max_length=12, default="queued")
    failure_code = models.CharField(max_length=32, blank=True, default="")
    disclosure_signature = models.CharField(max_length=64, blank=True, default="")
    size_bytes = models.PositiveBigIntegerField(default=0)
    # The previous application image still uses this column during rollback.
    download_ticket_id = models.CharField(max_length=32, null=True, blank=True)
    download_tickets = models.JSONField(default=dict, db_default={})
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        indexes = [models.Index(fields=["status", "created_at"], name="report_export_job_queue_idx")]
