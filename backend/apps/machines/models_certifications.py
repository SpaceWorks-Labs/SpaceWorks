"""Historical training types and grants, retained for records and exports (decision 319).

Machine access now comes from `access_grants`. The service and booking flags
record how a certification type was used before the conversion. Each grant
keeps its original expiry and revocation record as evidence of training.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class CertificationType(models.Model):
    """One historical training type for a class of machines in a makerspace."""

    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        on_delete=models.CASCADE,
        related_name="certification_types",
    )
    machine_type = models.ForeignKey(
        "machines.MachineType",
        on_delete=models.CASCADE,
        related_name="certification_types",
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    # NULL means no validity limit. Each issued grant keeps its own expiry.
    validity_days = models.PositiveIntegerField(null=True, blank=True)
    is_required_for_service = models.BooleanField(default=False)
    is_required_for_booking = models.BooleanField(default=False)
    # Historical active state of the training type.
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "machine_type", "name"],
                name="certificationtype_uniq_name",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.machine_type_id})"


class CertificationGrant(models.Model):
    """Records that one membership holds one certification, until revoked or expired."""

    certification_type = models.ForeignKey(
        "machines.CertificationType",
        on_delete=models.CASCADE,
        related_name="grants",
    )
    membership = models.ForeignKey(
        "makerspaces.MakerspaceMembership",
        on_delete=models.CASCADE,
        related_name="certification_grants",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certifications_granted",
    )
    granted_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certifications_revoked",
    )
    notes = models.TextField(blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["membership", "certification_type"],
                name="certgrant_member_type_idx",
            ),
        ]

    def __str__(self):
        return f"{self.membership_id} -> {self.certification_type_id}"

    def is_active(self, now=None):
        """Unrevoked and unexpired at ``now``. The single definition of a live grant."""
        if self.revoked_at is not None:
            return False
        moment = now or timezone.now()
        return self.expires_at is None or self.expires_at > moment
