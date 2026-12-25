"""After a gift's or sponsor's charge settles (the one settlement seam, `admission_settlement`).

Runs after the payment lock is released (same reason as admissions and ticket orders): the
gift is marked received, its 80G receipt frozen when one was asked for, and the giver thanked
with the receipt. A failure here never rolls back money received; staff can re-send.
"""

import logging

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit
from .gates import donation_write, require_fundraising_locked
from apps.payments.constants import PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)


def after_settlement(payment):
    transaction.on_commit(lambda: resume_settlement(payment))


def resume_settlement(payment):
    try:
        if payment.subject_type == "donation":
            return mark_gift(payment.subject_id, payment.status)
        return mark_sponsorship(payment.pk, payment.subject_id, payment.status)
    except Exception as exc:
        try:
            with donation_write(payment.makerspace_id, key=None) as space:
                audit.record(None, "donation.settlement_failed", makerspace=space, target=payment,
                             meta={"subject_type": payment.subject_type, "subject_id": payment.subject_id,
                                   "failure_type": type(exc).__name__})
        except Exception as audit_failure:
            logger.warning("donation_settlement_audit_failed", extra={
                "payment_id": payment.pk, "failure_type": type(audit_failure).__name__})
        logger.warning("donation_settlement_failed", extra={
            "payment_id": payment.pk, "failure_type": type(exc).__name__})
        return None


def received_on_receipt(donation):
    """When an offline gift's money arrived: the date on the receipt that currently stands.

    A gift belongs to that day, not to the day it was typed in or confirmed, so the list, the export,
    the reports and the tax receipt agree with Finance (which reads the receipt).
    """
    from apps.payments.models import ManualSettlement

    return ManualSettlement.objects.filter(
        payment__makerspace_id=donation.makerspace_id, payment__subject_type="donation",
        payment__subject_id=donation.pk, amended_by__isnull=True,
    ).order_by("-created_at", "-pk").values_list("received_at", flat=True).first()


def follow_receipt_date(payment, receipt):
    """A corrected receipt moves the gift to the corrected day. A tax receipt already issued stays."""
    from .models import Donation

    if payment.subject_type == "donation":
        Donation.objects.filter(pk=payment.subject_id, makerspace_id=payment.makerspace_id,
                                status=Donation.Status.PAID).update(paid_at=receipt.received_at)


def mark_gift(donation_id, status):
    from .models import Donation
    from .notices import notify_receipt
    from .tax_receipts import freeze

    with transaction.atomic():
        space_id = Donation.objects.filter(pk=donation_id).values_list("makerspace_id", flat=True).first()
        if space_id is None:
            return None
        require_fundraising_locked(space_id, key=None)  # Core money received always settles.
        donation = (Donation.objects.select_related("makerspace").select_for_update(of=("self",))
                    .filter(pk=donation_id, makerspace_id=space_id).first())
        if donation is None or donation.status != Donation.Status.PENDING:
            return donation
        if status in PAID_PAYMENT_STATUSES:
            received = received_on_receipt(donation) if status == "paid_offline" else None
            donation.status, donation.paid_at = Donation.Status.PAID, received or timezone.now()
            donation.save(update_fields=["status", "paid_at"])
            receipt = freeze(donation)
            audit.record(None, "donation.paid", makerspace=donation.makerspace, target=donation, meta={
                "donation_id": donation.pk, "status": status, "tax_receipt": bool(receipt)})
            notify_receipt(donation)
        else:
            donation.status, donation.cancelled_at = Donation.Status.CANCELLED, timezone.now()
            donation.save(update_fields=["status", "cancelled_at"])
            audit.record(None, "donation.cancelled", makerspace=donation.makerspace, target=donation,
                         meta={"donation_id": donation.pk, "status": status})
    return donation


@transaction.atomic
def mark_sponsorship(payment_id, charge_id, status):
    from .models import SponsorshipCharge

    from apps.audit.models import AuditLog

    charge = SponsorshipCharge.objects.select_related("makerspace").filter(pk=charge_id).first()
    if charge is not None and status in PAID_PAYMENT_STATUSES:
        require_fundraising_locked(charge.makerspace_id, key=None)
        lock_makerspaces((charge.makerspace_id,), role="lock_only")
        charge = SponsorshipCharge.objects.select_for_update().filter(pk=charge_id, makerspace_id=charge.makerspace_id).first()
        if charge is None or AuditLog.objects.filter(
            makerspace_id=charge.makerspace_id, target_type=charge._meta.label_lower, target_id=str(charge_id),
            action="sponsor.charge_paid", meta__payment_id=payment_id,
        ).exists():
            return charge
        audit.record(None, "sponsor.charge_paid", makerspace=charge.makerspace, target=charge, meta={
            "sponsor_id": charge.sponsor_id, "charge_id": charge.pk, "payment_id": payment_id, "status": status})
    return charge
