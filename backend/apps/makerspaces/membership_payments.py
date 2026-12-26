"""Membership-dues boundary: the debt is recorded atomically, the online rail is best-effort.

Same contract as the booking and event seams: a local ledger failure propagates and rolls
the activation back with it (a member must never be activated with their dues silently
dropped), while a provider failure after the debt is recorded only logs.
"""

import logging

from django.db import IntegrityError, transaction

from apps.audit import services as audit
from apps.payments.availability import charge_tracking_enabled, online_payments_enabled
from apps.payments.models import MakerspacePaymentSettings, Payment
from apps.payments.reconciliation import cancel_pending
from apps.payments.services import create_checkout, create_payment

logger = logging.getLogger(__name__)


def create_for_active_membership(membership, actor):
    makerspace = membership.makerspace
    from apps.makerspaces.membership_freeze import is_frozen
    if (
        makerspace.membership_dues_amount <= 0
        or not charge_tracking_enabled(makerspace, "membership")
        or is_frozen(membership)
    ):
        return None
    payment = _get_or_create(membership, actor or membership.user)
    try:
        if payment.status == Payment.Status.PENDING and online_payments_enabled(
            makerspace, "membership"
        ):
            _schedule_checkout(payment)
    except Exception:
        logger.exception("membership_checkout_schedule_failed", extra={"payment_id": payment.pk})
    return payment


def _get_or_create(membership, actor):
    makerspace = membership.makerspace
    lookup = {
        "makerspace": makerspace,
        "subject_type": Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
        "subject_id": membership.pk,
    }
    # Activation updates its timestamp under the membership lock. A settled charge is
    # idempotent within that activation only. Older receipts stay on the ledger.
    charges = Payment.objects.filter(**lookup)
    current = charges.filter(created_at__gte=membership.activated_at) if membership.activated_at else charges
    existing = current.first()
    if existing is not None:
        return existing
    # A legacy revocation may have left an older pending charge behind.
    from apps.makerspaces.membership_charge_holds import money_under_way
    older = charges.filter(status=Payment.Status.PENDING).first()
    if older is not None and money_under_way(older):
        return older  # money is on its way for it: it stays the charge to settle (decision 2356)
    cancel_pending(**lookup, actor=actor)
    currency = MakerspacePaymentSettings.for_makerspace(
        makerspace
    ).default_currency
    try:
        with transaction.atomic():
            return create_payment(
                **lookup,
                member=membership.user,
                amount=makerspace.membership_dues_amount,
                currency=currency,
                created_by=actor,
                subject_label="Membership dues",
                due_at=(membership.terms.filter(status="active").order_by("-starts_at")
                        .values_list("starts_at", flat=True).first()),
            )
    except IntegrityError:
        pending = current.filter(status=Payment.Status.PENDING).first()
        if pending is None:
            raise
        return pending


def _schedule_checkout(payment):
    def create_safely():
        try:
            create_checkout(payment)
        except Exception:
            logger.exception("membership_checkout_failed", extra={"payment_id": payment.pk})

    transaction.on_commit(create_safely)


def cancel_for_membership(membership, actor):
    lookup = {
        "makerspace": membership.makerspace,
        "subject_type": Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
        "subject_id": membership.pk,
    }
    try:
        with transaction.atomic():
            return cancel_pending(**lookup, actor=actor)
    except Exception:
        payment_ids = list(Payment.objects.filter(**lookup, status=Payment.Status.PENDING)
                           .values_list("pk", flat=True))
        meta = {"membership_id": membership.pk, "payment_ids": payment_ids}
        logger.exception("membership_dues_cancel_failed", extra=meta)
        audit.record(actor, "membership.dues_cancel_failed", makerspace=membership.makerspace,
                     target=membership, meta={"membership_id": membership.pk, "payment_ids": payment_ids})
        return None
