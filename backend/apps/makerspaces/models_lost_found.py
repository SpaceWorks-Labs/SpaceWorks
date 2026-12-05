"""Lost and found (decision 980): items left at the space, found -> claimed -> disposed.

Staff log an item; members browse the list of unclaimed items and may say "this is mine" (a claim request that
changes nothing by itself); staff then hand it over (`claimed`, to a member or a named visitor) or dispose of it
after the holding period (`disposed`). Rows are never deleted: the status stamps and the audit trail are the
record. The status only moves forward, enforced in the service and by the check constraint below.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q


class LostFoundItem(models.Model):
    class Status(models.TextChoices):
        FOUND = "found", "Found"
        CLAIMED = "claimed", "Claimed"
        DISPOSED = "disposed", "Disposed"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")
    description = models.CharField(max_length=160)
    details = models.CharField(max_length=500, blank=True, default="")
    found_on = models.DateField()
    found_location = models.CharField(max_length=120, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.FOUND)
    #: A member's "this is mine". It changes nothing by itself; staff decide.
    claim_requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                           on_delete=models.SET_NULL, related_name="+")
    claim_requested_at = models.DateTimeField(null=True, blank=True)
    claim_note = models.CharField(max_length=200, blank=True, default="")
    claimed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    claimed_by_name = models.CharField(max_length=80, blank=True, default="")
    claimed_at = models.DateTimeField(null=True, blank=True)
    disposed_at = models.DateTimeField(null=True, blank=True)
    disposal_note = models.CharField(max_length=200, blank=True, default="")
    logged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-found_on", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(status="found", claimed_at__isnull=True, disposed_at__isnull=True)
                           | Q(status="claimed", claimed_at__isnull=False, disposed_at__isnull=True)
                           | Q(status="disposed", disposed_at__isnull=False, claimed_at__isnull=True)),
                name="lost_found_status_consistent"),
        ]
        indexes = [models.Index(fields=["makerspace", "status", "found_on"], name="lost_found_status_idx")]

    def __str__(self):
        return f"lost and found item {self.pk}"
