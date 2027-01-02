"""No membership charge is cancelled while money for it may already be on its way.

Cancelling then keeps the money and gives nothing back. Two rules (decisions 2356 and 2367):
ending an APPLICATION waits until the payment is decided, while an active member can always be
removed or leave and the charge simply stays as it is, for staff to decide.
"""
from django.utils.translation import gettext

from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.payments import debits
from apps.payments.models import Payment

MEMBERSHIP_SUBJECTS = (Payment.SubjectType.MAKERSPACE_MEMBERSHIP, Payment.SubjectType.MEMBERSHIP_REQUEST,
                       Payment.SubjectType.MEMBERSHIP_TERM, Payment.SubjectType.MEMBERSHIP_TERM_START)


def money_under_way(payment):
    """The one question: "checked" (staff are deciding a recorded payment), "bank" (a debit runs) or ""."""
    from apps.payments.checkout_coordination import settlement_in_progress

    if payment.status != Payment.Status.PENDING:
        return ""
    if settlement_in_progress(payment):
        return "checked"
    return "bank" if debits.pending(payment) else ""


def refuse_while_money_under_way(actor, payment):
    """For ending an application: decide the payment first."""
    state = money_under_way(payment)
    if not state:
        return
    own = actor is not None and actor.pk == payment.member_id
    if state == "checked":
        raise AdmissionError("membership_payment_being_checked",
                             gettext("The space is checking your payment. Do not pay again.") if own
                             else gettext("Confirm or reject the recorded payment first."))
    raise AdmissionError("membership_bank_payment_pending",
                         gettext("Your bank payment is on its way. Do not pay again.") if own
                         else gettext("A bank payment is on its way. Wait until it arrives or fails."))
