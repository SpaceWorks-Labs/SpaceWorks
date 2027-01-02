"""Refunds: a separate ledger line, because a terminal Payment row may never change.

A refund is money going back on a charge that was collected online or offline. The Payment
row is immutable once terminal (Postgres trigger), so refund state lives here and only
here: one row per refund attempt, PENDING until the provider confirms, then SUCCEEDED or
FAILED. Manual refunds are immediately SUCCEEDED with an append-only receipt protected
by a Postgres trigger. Partial refunds are several rows; the invariant that
their (pending + succeeded) sum never exceeds the charge is enforced by the service
under the Payment row lock and re-checked in `clean()` as a last line of defence.
"""

from django.utils.translation import gettext
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum

from apps.payments.models_payment import Payment
from apps.payments.models_settings import currency_validator
from apps.payments.models_settlement import ManualSettlement
from apps.payments.money_model import MoneyDecimalField


class Refund(models.Model):
    class Provider(models.TextChoices):
        STRIPE = "stripe", "Stripe"
        RAZORPAY = "razorpay", "Razorpay"
        MANUAL = "manual", "Manual"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    #: Statuses that count against the refundable balance. A failed attempt returned
    #: nothing, so it must not block a retry.
    COUNTED_STATUSES = (Status.PENDING, Status.SUCCEEDED)

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = MoneyDecimalField(max_digits=13, decimal_places=3)
    currency = models.CharField(max_length=3, validators=[currency_validator])
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField(max_length=16, choices=Provider.choices)
    method = models.CharField(max_length=16, choices=ManualSettlement.Method.choices, blank=True, default="")
    # Financial slip/reference only, never a member's contact details or free-text PII.
    reference = models.CharField(max_length=64, blank=True, default="")
    refunded_at = models.DateTimeField(null=True, blank=True)
    amends = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="amended_by",
    )
    # Match attempts for one capture without storing a reusable provider handle.
    capture_payment_key = models.CharField(max_length=64, blank=True, db_default="", default="")
    request_key_hash = models.CharField(max_length=64, blank=True, db_default="", default="", editable=False)
    external_refund_id = models.CharField(max_length=255, null=True, blank=True)
    # Legacy approvals are marked as possibly attempted at creation; recovery
    # must look up the provider outcome before retrying within its key lifetime.
    dispatch_requested = models.BooleanField(db_default=False, default=False, editable=False)
    dispatch_attempted_at = models.DateTimeField(null=True, editable=False)
    # When the request really went to the provider (`dispatch_attempted_at` also moves on a lookup),
    # and the first complete listing that did not know it.
    first_sent_at = models.DateTimeField(null=True, editable=False)
    last_sent_at = models.DateTimeField(null=True, editable=False)
    not_found_at = models.DateTimeField(null=True, editable=False)
    # Staff-authored, short, shown on the receipt. Financial metadata: never a person's
    # contact details or free-form PII -- the same rule as `Payment.subject_label`.
    reason = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, related_name="created_refunds"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["provider", "capture_payment_key"], condition=~models.Q(capture_payment_key=""),
                         name="refund_capture_key_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(provider="manual", status="succeeded", refunded_at__isnull=False,
                             settled_at__isnull=False, external_refund_id__isnull=True,
                             method__in=ManualSettlement.Method.values)
                    | (~models.Q(provider="manual") & models.Q(method="", reference="", refunded_at__isnull=True))
                ),
                name="refund_manual_receipt_required",
            ),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="refund_amount_positive"),
            models.CheckConstraint(
                condition=~models.Q(provider="manual") | models.Q(capture_payment_key=""),
                name="refund_capture_online_only",
            ),
            # Scoped by provider for the same reason as Payment's external ids: two
            # vendors are free to mint the same opaque id.
            models.UniqueConstraint(
                fields=["provider", "external_refund_id"],
                name="refund_external_once_per_provider",
                condition=models.Q(external_refund_id__isnull=False),
            ),
            models.UniqueConstraint(fields=["payment", "request_key_hash"], condition=~models.Q(request_key_hash=""),
                                    name="refund_request_key_once"),
        ]

    def __str__(self):
        return f"Refund {self.pk} ({self.status}) on payment {self.payment_id}"

    @classmethod
    def counted_total(cls, payment, *, capture=None, exclude_pk=None, replacing=None):
        """Sum of refunds that hold or have returned money on `payment`."""
        rows = cls.objects.filter(payment=payment, status__in=cls.COUNTED_STATUSES, amended_by__isnull=True)
        from apps.payments.refund_policy import refund_capture_keys

        rows = rows.filter(capture_payment_key__in=refund_capture_keys(payment, capture))
        if replacing is not None:
            rows = rows.exclude(pk=replacing)
        if exclude_pk is not None:
            rows = rows.exclude(pk=exclude_pk)
        return rows.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    #: Set by `save` for the one change a released refund may make; its money has already left.
    _booking_late = False

    def clean(self):
        self.currency = (self.currency or "").lower()
        currency_validator(self.currency)
        if self.amount is None or self.amount <= 0:
            raise ValidationError({"amount": gettext("Refund amount must be positive.")})
        if self.provider == self.Provider.MANUAL:
            if not self.refunded_at or not self.settled_at or self.method not in ManualSettlement.Method.values:
                raise ValidationError(gettext("A manual refund needs method and refund date."))
            if self.status != self.Status.SUCCEEDED or self.external_refund_id is not None:
                raise ValidationError(gettext("A manual refund records money already returned."))
        if self.amends_id:
            previous = type(self).objects.filter(pk=self.amends_id).first()
            if (not previous or previous.provider != self.provider or
                    previous.payment_id != self.payment_id or previous.amount != self.amount or
                    previous.currency != self.currency or self.amends_id == self.pk or
                    (self.provider != self.Provider.MANUAL and  # only a late provider failure (decision 2198)
                     (self.status != self.Status.FAILED or previous.status != self.Status.SUCCEEDED))):
                raise ValidationError(gettext("A correction must replace the same refund amount and currency."))
        if self.status in self.COUNTED_STATUSES and self.payment_id:
            payment = Payment.objects.filter(pk=self.payment_id).only("amount", "currency", "status").first()
            if payment and self.currency != payment.currency:
                raise ValidationError({"currency": gettext("A refund must match the payment currency.")})
            if payment and self.provider == self.Provider.MANUAL and payment.status != Payment.Status.PAID_OFFLINE:
                raise ValidationError(gettext("Only offline-settled payments accept manual refunds."))
            if payment is not None:
                from apps.payments.refund_policy import capture_for_refund, refund_principal

                capture = None
                if self.capture_payment_key:
                    capture = capture_for_refund(payment, self.capture_payment_key)
                    if capture is None or self.provider != payment.provider:
                        raise ValidationError(gettext("The refund must match a captured payment."))
                if self._booking_late:
                    return
                total = self.counted_total(payment, capture=capture, exclude_pk=self.pk, replacing=self.amends_id)
                if total + self.amount > refund_principal(payment, capture):
                    raise ValidationError({"amount": gettext("Refunds exceed the payment amount.")})

    def _is_late_success(self, original):
        """Released as never made, then made after all: the provider's own id arrives for the first time,
        for exactly the amount and currency that were asked (decision 2274)."""
        return (original["status"] == self.Status.FAILED and self.status == self.Status.SUCCEEDED
                and original["provider"] == self.provider and not original["external_refund_id"]
                and bool(self.external_refund_id) and original["amount"] == self.amount
                and original["currency"] == self.currency)

    def save(self, *args, **kwargs):
        self._booking_late = False
        if self.pk:
            original = (
                type(self).objects.filter(pk=self.pk).values(
                    "status", "amount", "currency", "external_refund_id", "payment_id", "provider",
                    "capture_payment_key", "request_key_hash").first()
            )
            if original and original["provider"] == self.Provider.MANUAL:
                raise ValidationError(gettext("Manual refunds are append-only."))
            self._booking_late = bool(original) and self._is_late_success(original)
            if original and not self._booking_late and original["status"] != self.Status.PENDING and (
                original["status"] != self.status or original["amount"] != self.amount
            ):
                raise ValidationError(gettext("Settled refunds are immutable."))
            if original and original["capture_payment_key"] != self.capture_payment_key:
                raise ValidationError(gettext("A refund cannot move between captures."))
            if original and original["payment_id"] != self.payment_id:
                raise ValidationError(gettext("A refund cannot move between payments."))
            if original and original["request_key_hash"] != self.request_key_hash:
                raise ValidationError(gettext("A refund's request key cannot change."))
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.provider == self.Provider.MANUAL:
            raise ValidationError(gettext("Manual refunds are append-only."))
        return super().delete(*args, **kwargs)
