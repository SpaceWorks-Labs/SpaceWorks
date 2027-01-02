"""Deployment-local byte debt for uploads that do not yet have an attachment."""
from django.db import models


class StorageQuotaReservation(models.Model):
    """Byte debt for one staged upload, kept as a permanent custody receipt.

    A receipt is never deleted, released or not (owner decision O1, line-spaces-03-r2):
    a request accepted just before expiry can still write its object late, so the
    sweep re-deletes the receipt's keys every 360 minutes (`expires_at` is pushed
    6 hours ahead after each confirmed deletion). When a re-delete fails or is
    skipped, `next_attempt_at` backs the row off for 720 minutes so it cannot hold
    the head of the queue (O2); a successful pass clears it.
    """

    # No User FK: this is object-storage coordination, never identity or authority.
    # The presign/attachment's existing audit record attributes the human action.
    # Preserve the source tenant id and exact-key debt after tenant purge. There
    # is deliberately no DB FK/cascade: this deployment-local receipt outlives
    # its parent, just like abandoned-upload reconciliation. Keeping the source
    # id (rather than NULL) also keeps generated RLS scoped after deletion.
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.DO_NOTHING, db_constraint=False)
    object_key = models.CharField(max_length=512, unique=True)
    final_key = models.CharField(max_length=512)
    staging_key = models.CharField(max_length=560)
    bucket = models.CharField(max_length=255)
    final_bucket = models.CharField(max_length=255)
    storage_endpoint = models.CharField(max_length=512, blank=True)
    kind = models.CharField(max_length=20)
    size_bytes = models.PositiveBigIntegerField()
    converted = models.BooleanField(default=False)
    cleaning = models.BooleanField(default=False)
    released = models.BooleanField(default=False)
    expires_at = models.DateTimeField(db_index=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    # Fingerprint of the e-mail address a person without an account proved for this upload (decision 2278).
    # Cleared once the photo is used or its room is given back.
    proven_address = models.CharField(max_length=64, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)
