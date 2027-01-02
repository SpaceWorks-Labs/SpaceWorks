"""backend-B25-r9 F7: the bank already took this money back, so it is not offered again. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.payments.models import Refund
from apps.payments.refund_policy import refundable_balance, unrefunded_balance
from apps.payments.serializers_refund_cases import RefundCaseSerializer
from apps.payments.serializers_reconciliation import PaymentReconciliationSerializer


def _payment(*disputes, refunds=()):
    return NS(amount=D(200), currency="usd", capture_flags=NS(all=lambda: []), refunds=NS(all=lambda: list(refunds)),
              disputes=NS(all=lambda: [NS(status=status, amount=D(amount), currency=(*more, "USD")[0])
                                        for status, amount, *more in disputes]))


@pytest.mark.parametrize(("disputes", "refunded", "left"), [
    ([("lost", 200)], 0, 0),
    ([("lost", 100)], 0, 100),
    ([("lost", 100)], 60, 40),
    ([("lost", 200)], 60, 0),
    ([("open", 200)], 0, 200),
    ([("under_review", 200)], 0, 200),
    ([("won", 200)], 0, 200),
    ([], 0, 200),
    ([("lost", 50, "")], 0, 150),      # an old row without a currency is the charge's own
    ([("lost", 50, "kwd")], 0, 200),   # O4: no amount of this charge; staff look it up
])
def test_only_a_lost_dispute_lowers_what_can_be_refunded(monkeypatch, disputes, refunded, left):
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, payment, capture=None: D(refunded)))
    payment = _payment(*disputes)

    assert refundable_balance(payment) == left
    assert unrefunded_balance(payment) == 200 - refunded  # a dispute cancels nothing (decision 71)


def test_the_decision_screen_names_what_the_bank_took():
    case = NS(payment=_payment(("lost", 150)), separate_capture=False)
    serializer = RefundCaseSerializer()

    assert D(serializer.get_refundable_balance(case)) == 50
    assert D(serializer.get_lost_to_dispute(case)) == 150


def test_a_loss_in_another_currency_is_shown_to_staff_not_subtracted():
    payment = _payment(("lost", 50, "kwd"), ("open", 9, "kwd"))
    payment.status = "paid_online"
    for found in (RefundCaseSerializer().get_lost_in_other_currency(NS(payment=payment, separate_capture=False)),
                  PaymentReconciliationSerializer().get_lost_in_other_currency(payment)):
        assert [(D(row["amount"]), row["currency"]) for row in found] == [(D(50), "kwd")]


@pytest.mark.parametrize(("status", "left"), [("paid_online", 50), ("paid_offline", 50), ("pending", 0)])
def test_the_payment_row_says_what_a_refund_may_be(status, left):
    payment = _payment(("lost", 150))
    payment.status = status
    serializer = PaymentReconciliationSerializer()

    assert (D(serializer.get_refundable_balance(payment)), D(serializer.get_lost_to_dispute(payment))) == (left, 150)
