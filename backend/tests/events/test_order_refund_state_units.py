"""backend-B25-r9 F6: what the buyer reads about the money of an ended place. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events.orders_refund_state import order_state, place_state
from apps.events.orders_returned import tally


def _case(pk, status, *dues, refund=None, due=0, **snapshot):
    rows = [NS(pk=100 + seat, seat_id=seat, amount=D(amount), kind="seat_cancelled") for seat, amount in dues]
    return NS(pk=pk, payment_id=1, status=status, refund_id=refund, due_amount=D(due), approved_amount=None,
              policy_snapshot=snapshot, event_order_dues=NS(all=lambda: rows))


def _refund(amount, status="succeeded"):
    return NS(pk=1, amount=D(amount), status=status, amends_id=None, capture_payment_key="")


def _place(refunds, cases, declined=(), names=None):
    return place_state(11, tally(refunds, cases, names or {}, {}), set(declined))


def test_a_split_case_still_waits():
    """The case of 100 was closed by a late refund; the 40 of this place waits in the new one."""
    closed = _case(5, "approved", (11, 40), (12, 60), refund=1, moved_due_ids=[111])
    rest = _case(6, "open", due=40, due_ids=[111])
    assert _place([_refund(60)], [closed, rest]) == {"state": "waiting", "amount": "40"}


@pytest.mark.parametrize(("refunds", "case", "declined", "state"), [
    ([_refund(40)], _case(5, "approved", (11, 40), refund=1), (), {"state": "paid", "amount": "40"}),
    ([_refund(40, "pending")], _case(5, "approved", (11, 40), refund=1), (), {"state": "sent", "amount": "40"}),
    ([], _case(5, "declined", (11, 40)), {11}, {"state": "declined", "amount": None}),
    ([], _case(5, "approval_failed", (11, 40), due=40), (), {"state": "waiting", "amount": "40"}),
    ([], _case(5, "open", (12, 40), due=40), (), None),
])
def test_each_decision_has_its_state(refunds, case, declined, state):
    assert _place(refunds, [case], declined) == state


def test_a_refund_by_hand_for_the_place_is_paid():
    assert _place([_refund(40)], [], names={1: [(11, D(40))]}) == {"state": "paid", "amount": "40"}


@pytest.mark.parametrize(("cases", "counted", "on_way", "state"), [
    ([_case(5, "open", due=100)], 0, False, {"state": "waiting", "amount": "100"}),
    ([_case(5, "approved")], 100, True, {"state": "sent", "amount": "100"}),
    ([_case(5, "approved")], 100, False, {"state": "paid", "amount": "100"}),
    ([_case(5, "declined")], 0, False, {"state": "declined", "amount": None}),
    ([], 0, False, None),
])
def test_an_order_that_could_not_be_seated(cases, counted, on_way, state):
    assert order_state(cases, D(counted), on_way=on_way) == state
