"""backend-B25-r8 F1: what staff declined or cut never looks as if it can still be offered. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import place_money as module

DROP = {"source": "price_drop", "item": "registration:77", "share": "20"}
CHEAPER = {"reason_code": "ticket_type_changed", "registration_id": 77, "share": "200"}


def _case(status, *, shares=(), dues=(), due=0, approved=None):
    return NS(pk=5, status=status, policy_snapshot={"shares": list(shares)}, due_amount=D(due),
              approved_amount=None if approved is None else D(approved), event_order_dues=NS(all=lambda: list(dues)))


@pytest.mark.parametrize(("seat", "cases", "declined"), [
    (None, [_case("declined", shares=[CHEAPER], due=200)], 200),
    (NS(pk=11), [_case("declined", dues=[NS(pk=1, seat_id=11, kind="type_change", amount=D(200))], due=200)], 200),
    (None, [_case("approved", shares=[DROP], due=20, approved=10)], 10),
    (NS(pk=11), [_case("approved", shares=[DROP], due=20, approved=10)], 10),
    (None, [_case("void", shares=[DROP, CHEAPER], due=220)], 0),
    (NS(pk=11), [_case("declined", dues=[NS(pk=1, seat_id=11, kind="seat_cancelled", amount=D(100))], due=100)], 0),
])
def test_declined_is_everything_offered_and_refused(seat, cases, declined):
    payment = NS(refund_cases=NS(all=lambda: cases))

    assert module._declined(payment, NS(pk=77), seat) == declined


def test_a_reader_owes_only_the_rest_after_a_decline():
    """300 changed to 100, the 200 declined, then a price of 80: 20 is owed, not 220."""
    charge = module.ChargeMoney(payment=None, payer_id=1, paid=D(300), declined=D(200))

    assert (charge.left, charge.offerable) == (300, 100)
    assert charge.offerable - D(80) == 20
