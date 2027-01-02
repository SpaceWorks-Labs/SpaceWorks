"""The money of an application that is ending: when it must wait, and the refund it leaves behind."""
from datetime import timedelta

from django.db import transaction

from apps.makerspaces.models import MembershipRequest
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import Payment

CLOSED_UNFULFILLED = ("expired", "canceled", "revoked")
LATE_NEWS = timedelta(days=7)


@transaction.atomic
def open_admission_refund(payment, *, actor=None):
    from apps.payments.models import RefundCase
    from apps.payments.services_refund_partial import add_due_share

    payment = Payment.objects.select_for_update().get(pk=payment.pk, makerspace_id=payment.makerspace_id)
    if payment.status not in PAID_PAYMENT_STATUSES or payment.refund_cases.filter(
        policy_snapshot__shares__contains=[{"reason_code": "membership_cancelled", "unfulfilled_admission": True}],
    ).exists():
        return None
    from apps.makerspaces.membership_plan_promise import time_known
    snapshot = {"unfulfilled_admission": True}
    if not time_known(payment):  # staff decide: it may have been paid before the deadline
        snapshot["payment_time_unknown"] = True
    case = add_due_share(payment, amount=payment.amount, reason_code=RefundCase.ReasonCode.MEMBERSHIP_CANCELLED,
                         actor=actor, snapshot=snapshot)
    notify_refund_due(payment)
    return case


def notify_refund_due(payment):
    """Tell the applicant, once per closed application, that their money is to come back."""
    from apps.makerspaces.membership_admission_notifications import notify_admission

    row = MembershipRequest.objects.filter(admission_payment=payment, makerspace_id=payment.makerspace_id).first()
    if row is not None and row.state in CLOSED_UNFULFILLED:
        notify_admission(row, "refund_due")


def _keep_for_payer(row, payment, now):
    """An unpaid application is not cancelled under a running debit, nor while staff are deciding an
    offline payment of it (their confirmation or rejection ends that), nor until a week after its time
    to pay is over, so that money committed in time can still be recorded (decision 2333)."""
    from apps.makerspaces.membership_plan_promise import payable_until
    from apps.payments import debits
    from apps.payments.checkout_coordination import settlement_in_progress

    if payment.status != Payment.Status.PENDING:
        return False
    if debits.pending(payment) or settlement_in_progress(payment):
        return True
    end = payable_until(row, payment)
    if now < end and row.expires_at < end:  # also gives applications open at the update the longer expiry
        row.expires_at = end
        row.save(update_fields=["expires_at"])
    return now < end + LATE_NEWS


def refuse_while_payment_checked(actor, row):
    """Ending an application waits until its payment is decided (decision 2356)."""
    from apps.makerspaces.membership_charge_holds import refuse_while_money_under_way

    if row.admission_payment_id:
        refuse_while_money_under_way(actor, row.admission_payment)
