"""Waived, left, then paid on a checkout page that was still open (PostgreSQL, backend-B05-r13)."""
import pytest
from django.db import transaction

from apps.makerspaces.membership_revocation import revoke_membership
from apps.payments.models import Payment, RefundCase
from apps.payments.reconciliation import reconcile_payments
from apps.payments.terminal_settlement import handle_razorpay_paid_after_terminal, handle_stripe_paid_after_terminal
from tests.makerspaces.test_b05_r13_leave_then_decide import KINDS, _member_who_owes

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("provider", ["stripe", "razorpay"])
@pytest.mark.parametrize("kind", KINDS)
def test_money_for_a_waived_charge_of_somebody_who_left_is_owed_back(kind, provider):
    space, staff, _, membership, payment = _member_who_owes(kind)
    reconcile_payments(actor=staff, makerspace_id=space.pk, payment_ids=[payment.pk],
                       target_status=Payment.Status.WAIVED)
    revoke_membership(staff, membership)
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if provider == "stripe":
            handle_stripe_paid_after_terminal(locked, event_id="evt_late", intent_id="pi_late")
        else:
            handle_razorpay_paid_after_terminal(locked, event_id="evt_late", payment_id="pay_late")
    case = RefundCase.objects.get()
    assert (case.payment_id, case.kind, case.due_amount) == (payment.pk, "due", payment.amount)
