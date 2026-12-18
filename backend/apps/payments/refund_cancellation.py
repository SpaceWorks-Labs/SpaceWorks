"""One seam for "the thing this charge paid for will not happen".

`cancel_or_hold` wraps `reconciliation.cancel_pending`: a PENDING charge is voided as
before; a charge that was already PAID (online or offline) stays exactly as it is and
instead gets a refund case for whatever the policy says is owed. Money is never sent
back here -- a staff approval does that.
"""

from django.db import transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces

from apps.payments.models import Payment
from apps.payments.reconciliation import cancel_pending
from apps.payments.constants import PAID_PAYMENT_STATUSES


@transaction.atomic
def cancel_or_hold(*, makerspace, subject_type, subject_id, actor, reason_code, cancelled_at=None):
    lock_makerspaces((makerspace.pk,), role="write", serialize=True)
    payment = cancel_pending(makerspace=makerspace, subject_type=subject_type, subject_id=subject_id, actor=actor)
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return payment
    from apps.payments.services_refund_cases import open_due_case
    open_due_case(payment, reason_code=reason_code, actor=actor, cancelled_at=cancelled_at)
    return payment


@transaction.atomic
def record_pending_release_failure(*, makerspace, subject_type, subject_id, actor):
    lock_makerspaces((makerspace.pk,), role="write")
    payment = Payment.objects.select_for_update().filter(
        makerspace=makerspace, subject_type=subject_type, subject_id=subject_id,
        status=Payment.Status.PENDING,
    ).first()
    if payment is None:
        return False
    record_release_failure(payment, actor)
    return True


def record_release_failure(payment, actor):
    audit.record(actor, "payment.release_failed", makerspace=payment.makerspace, target=payment, meta={
        "payment_id": payment.pk, "subject_type": payment.subject_type, "subject_id": payment.subject_id,
        "amount": str(payment.amount), "currency": payment.currency,
    })


@transaction.atomic
def hold_settled(*, makerspace, subject_type, subject_id, actor, reason_code, cancelled_at=None):
    """Assess a SETTLED charge only; never void anything. For the payment that bought a
    membership term, whose own subject (the previous term) is not what was cancelled."""
    payment = Payment.objects.filter(makerspace=makerspace, subject_type=subject_type,
                                     subject_id=subject_id).first()
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return None
    from apps.payments.services_refund_cases import open_due_case
    return open_due_case(payment, reason_code=reason_code, actor=actor, cancelled_at=cancelled_at)
