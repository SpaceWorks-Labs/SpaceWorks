"""Resume paid admissions after releasing the ledger's payment lock.

Admission services lock the makerspace, request, then payment. A settlement already
owns the payment lock, so calling admission inline could invert that lock order.
Post-commit failure never rolls back money received; the admission sweep retries it.
"""

import logging

from django.db import transaction

from apps.payments.models import Payment
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES, PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)


def resume_admission_after_settlement(payment):
    if payment.subject_type == Payment.SubjectType.EVENT_ORDER:
        _resume_event_order(payment)
        return
    if payment.subject_type == Payment.SubjectType.SHOP_ORDER:
        # Lane L22: a settled shop order sells its held stock after the payment lock is released.
        # It comes BEFORE the gift branch: a shop order is account-less too, but not a gift.
        from apps.shop.settlement import after_settlement as after_shop_settlement
        after_shop_settlement(payment)
        return
    if payment.subject_type in (Payment.SubjectType.DONATION, Payment.SubjectType.SPONSORSHIP):
        from apps.payments.donations.settlement import after_settlement  # lane L18

        after_settlement(payment)
        return
    from apps.makerspaces.membership_charge_holds import MEMBERSHIP_SUBJECTS

    if payment.subject_type not in MEMBERSHIP_SUBJECTS or payment.status not in set(PAID_OR_WAIVED_PAYMENT_STATUSES):
        return
    payment_id = payment.pk

    def resume():
        try:
            from apps.makerspaces.membership_admission_payments import resume_after_payment

            resume_after_payment(payment_id)
        except Exception as exc:
            logger.warning("membership_admission_resume_failed", extra={
                "payment_id": payment_id, "failure_type": type(exc).__name__,
            })

    def give_back():
        try:  # the member left while this payment was being checked; the refund sweep retries it
            from apps.makerspaces.membership_left_charges import open_case_for_late_money

            open_case_for_late_money(payment_id)
        except Exception as exc:
            logger.warning("membership_late_money_failed", extra={
                "payment_id": payment_id, "failure_type": type(exc).__name__,
            })

    if payment.subject_type == Payment.SubjectType.MEMBERSHIP_REQUEST:
        transaction.on_commit(resume)
    if payment.status in PAID_PAYMENT_STATUSES:
        transaction.on_commit(give_back)


def _resume_event_order(payment):
    """Lane L6: a paid ticket order seats its attendees after the payment lock is released."""
    if payment.status not in set(PAID_OR_WAIVED_PAYMENT_STATUSES):
        return
    order_id = payment.subject_id

    def resume():
        try:
            from apps.events.orders_settlement import settle_paid_order

            settle_paid_order(order_id)
        except Exception as exc:
            logger.warning("event_order_settlement_failed", extra={
                "order_id": order_id, "failure_type": type(exc).__name__,
            })

    transaction.on_commit(resume)
