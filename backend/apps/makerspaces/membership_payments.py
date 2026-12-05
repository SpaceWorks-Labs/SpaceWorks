"""Membership-dues boundary: the debt is recorded atomically, the online rail is best-effort.

Same contract as the booking and event seams: a local ledger failure propagates and rolls
the activation back with it (a member must never be activated with their dues silently
dropped), while a provider failure after the debt is recorded only logs.
"""

import logging

from django.db import IntegrityError, transaction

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
    existing = Payment.objects.filter(**lookup).first()
    if existing is not None:
        return existing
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
        return Payment.objects.get(**lookup)


def _schedule_checkout(payment):
    def create_safely():
        try:
            create_checkout(payment)
        except Exception:
            logger.exception("membership_checkout_failed", extra={"payment_id": payment.pk})

    transaction.on_commit(create_safely)


def cancel_for_membership(membership, actor):
    try:
        return cancel_pending(
            makerspace=membership.makerspace,
            subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
            subject_id=membership.pk,
            actor=actor,
        )
    except Exception:
        return None
