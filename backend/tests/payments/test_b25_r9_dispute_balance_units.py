"""backend-B25-r9 F7: the bank already took this money back, so it is not offered again. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.payments.models import Refund
from apps.payments.refund_policy import refundable_balance, unrefunded_balance
from apps.payments.serializers_refund_cases import RefundCaseSerializer


def _payment(*disputes, refunds=()):
    return NS(amount=D(200), currency="usd", capture_flags=NS(all=lambda: []), refunds=NS(all=lambda: list(refunds)),
              disputes=NS(all=lambda: [NS(status=status, amount=D(amount)) for status, amount in disputes]))


@pytest.mark.parametrize(("disputes", "refunded", "left"), [
    ([("lost", 200)], 0, 0),
    ([("lost", 100)], 0, 100),
    ([("lost", 100)], 60, 40),
    ([("lost", 200)], 60, 0),
    ([("open", 200)], 0, 200),
    ([("under_review", 200)], 0, 200),
    ([("won", 200)], 0, 200),
    ([], 0, 200),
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
