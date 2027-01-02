from django.utils.translation import gettext_noop
import uuid

from django.conf import settings
from django.db import models
from apps.encryption.mappers import ScopedPiiModelMixin
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.hardware_requests.constants import REQUEST_ISSUED, REQUEST_PARTIALLY_RETURNED


class HardwareRequest(ScopedPiiModelMixin, models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", gettext_noop("Draft")
        PENDING_APPROVAL = "pending_approval", gettext_noop("Pending Approval")
        REJECTED = "rejected", gettext_noop("Rejected")
        ACCEPTED = "accepted", gettext_noop("Accepted")
        ISSUED = REQUEST_ISSUED, gettext_noop("Issued")
        PARTIALLY_RETURNED = REQUEST_PARTIALLY_RETURNED, gettext_noop("Partially Returned")
        RETURNED = "returned", gettext_noop("Returned")
        CLOSED_WITH_ISSUE = "closed_with_issue", gettext_noop("Closed with Issue")
        # Terminal exits from pending/accepted (inventory D1, #77): the borrower or staff
        # withdrew it, or an accepted request was not collected in time. Both release any
        # reservation through the availability module.
        CANCELLED = "cancelled", gettext_noop("Cancelled")
        EXPIRED = "expired", gettext_noop("Expired")

    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        on_delete=models.CASCADE,
        related_name="hardware_requests",
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="hardware_requests",
    )
    requester_username = models.TextField()
    requester_name = models.TextField(blank=True, default="")
    requester_contact_email = models.TextField(blank=True)
    requester_contact_phone = models.TextField(blank=True)
    requester_contact_verified = models.BooleanField(default=True)
    submission_key_fingerprint = models.CharField(max_length=64, blank=True, db_default="", default="")
    submission_payload_fingerprint = models.CharField(max_length=64, blank=True, db_default="", default="")
    anonymous_idempotency_key_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        default="",
    )
    anonymous_payload_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        default="",
    )
    status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.PENDING_APPROVAL,
        db_index=True,
    )
    requested_for = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    accepted_at = models.DateTimeField(null=True)
    # The pickup window (loans.reservations / loans.pickup_windows): when the borrower
    # wants to collect, and the deadline after which an accepted request expires.
    pickup_from = models.DateTimeField(null=True, blank=True)
    pickup_until = models.DateTimeField(null=True, blank=True)
    assigned_box = models.ForeignKey(
        "boxes.Box",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    issued_at = models.DateTimeField(null=True)
    return_due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    return_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    return_reminder_retry_at = models.DateTimeField(null=True, blank=True)
    renewal_count = models.PositiveIntegerField(default=0)
    issue_evidence = models.OneToOneField(
        "evidence.EvidencePhoto",
        null=True,
        on_delete=models.PROTECT,
        related_name="issued_request",
    )
    issue_remark = models.TextField(blank=True)
    box_issue_checklist = models.JSONField(default=list, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    closed_at = models.DateTimeField(null=True)
    public_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["makerspace", "status"]),
            models.Index(
                fields=["makerspace", "status", "-created_at"],
                name="hwreq_ms_status_created_idx",
            ),
            models.Index(
                fields=["makerspace", "status", "-issued_at", "-created_at"],
                name="hwreq_ms_status_issued_idx",
            ),
            models.Index(
                fields=["makerspace", "status", "-updated_at", "-created_at"],
                name="hwreq_ms_status_updated_idx",
            ),
            models.Index(
                fields=["makerspace", "status", "-closed_at"],
                name="hwreq_ms_status_closed_idx",
            ),
            models.Index(
                fields=["return_due_at", "id"],
                name="hwreq_return_reminder_due_idx",
                condition=models.Q(
                    return_reminder_sent_at__isnull=True,
                    status__in=list(ACTIVE_LOAN_STATUSES),
                ),
            ),
            models.Index(
                fields=["pickup_until", "id"],
                name="hwreq_pickup_expiry_idx",
                condition=models.Q(status="accepted", pickup_until__isnull=False),
            ),
            models.Index(
                fields=["makerspace", "status"],
                name="hwreq_anon_pending_idx",
                condition=(
                    models.Q(status="pending_approval")
                    & ~models.Q(anonymous_idempotency_key_fingerprint="")
                ),
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "submission_key_fingerprint"],
                condition=~models.Q(submission_key_fingerprint=""),
                name="uniq_hwreq_submission_key",
            ),
            models.UniqueConstraint(
                fields=["assigned_box"],
                condition=models.Q(
                    status__in=list(ACTIVE_LOAN_STATUSES)
                ),
                name="uniq_active_loan_per_box",
            ),
            models.UniqueConstraint(
                fields=["makerspace", "anonymous_idempotency_key_fingerprint"],
                condition=~models.Q(anonymous_idempotency_key_fingerprint=""),
                name="uniq_hwreq_anon_idempotency",
            ),
        ]


class HardwareRequestItem(models.Model):
    issue_checklist = models.JSONField(default=list, blank=True)
    request = models.ForeignKey(
        HardwareRequest,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "inventory.InventoryProduct",
        on_delete=models.PROTECT,
        related_name="+",
    )
    requested_quantity = models.PositiveIntegerField()
    accepted_quantity = models.PositiveIntegerField(default=0)
    issued_quantity = models.PositiveIntegerField(default=0)
    returned_quantity = models.PositiveIntegerField(default=0)
    damaged_quantity = models.PositiveIntegerField(default=0)
    missing_quantity = models.PositiveIntegerField(default=0)
    # Units rejected as broken at handover (never issued; sent to the needs_fix bucket).
    needs_fix_quantity = models.PositiveIntegerField(default=0)
    # Returned units held for an unresolved self-checkout problem report.
    quarantined_quantity = models.PositiveIntegerField(db_default=0, default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(requested_quantity__gte=1),
                name="req_item_qty_positive",
            ),
        ]


from apps.hardware_requests.return_models import (  # noqa: E402
    RequesterAccountability,
    ReturnEvent,
)
from apps.hardware_requests.asset_link_models import HardwareRequestItemAsset  # noqa: E402
from apps.hardware_requests.self_checkout_models import (  # noqa: E402
    PublicProblemReport,
    PublicToolLoan,
)
from .models_replay import ReplayCommand
from .models_loans import LoanReservationPolicy, LoanWaitlistEntry  # noqa: E402,F401
