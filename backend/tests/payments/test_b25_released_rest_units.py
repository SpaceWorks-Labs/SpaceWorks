"""backend-B25-r6 F1: a late refund pays its case only what it asked then; the rest stays open. No database."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest

from apps.events.orders_returned import tally
from apps.payments import services_refund_cases as cases_module
from apps.payments.models import RefundCase

WHEN = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _setup(monkeypatch, *, balance="1000"):
    rows, opened = MagicMock(), Mock(side_effect=lambda **fields: NS(pk=10, **fields))
    rows.filter.return_value.exists.return_value = True
    rows.create = opened
    monkeypatch.setattr(RefundCase, "objects", rows)
    monkeypatch.setattr(cases_module, "record_case", Mock())
    monkeypatch.setattr(cases_module, "_notify", Mock())
    monkeypatch.setattr(cases_module, "refundable_balance", lambda _payment: D(balance))
    monkeypatch.setattr(cases_module, "round_down", lambda amount, _currency: amount)
    return opened


def _case(*, due, at_release, refund_id=3, kind="due", released_kind="due", shares=(), dues=()):
    return NS(pk=9, payment=NS(currency="usd"), kind=kind, area="events", reason_code="member_request",
              refund_id=refund_id, due_amount=D(due), save=Mock(), status="approval_failed",
              policy_snapshot={"shares": list(shares)}, event_order_dues=NS(all=lambda: list(dues)),
              released=({"due_amount": str(at_release), "kind": released_kind, "shares": 1}, WHEN))


@pytest.mark.parametrize(("case", "rest"), [
    (dict(due=60, at_release=40), 20),
    (dict(due=60, at_release=60), None),  # staff approved 40 of 60 on purpose: the 20 stays closed
    (dict(due=100, at_release=0, kind="due", released_kind="request"), 60),  # replaced by a cancellation
    (dict(due=70, at_release=40, refund_id=4), 30),  # a refund the provider took back joined it
])
def test_only_what_was_added_after_the_release_stays_open(monkeypatch, case, rest):
    opened, case = _setup(monkeypatch), _case(**case)
    refund = NS(pk=3, amount=D(40))

    cases_module.approve_released_cases([case], refund, actor=None)

    assert (case.status, case.refund) == ("approved", refund)
    if rest is None:
        opened.assert_not_called()
        return
    assert opened.call_args.kwargs["due_amount"] == rest
    assert opened.call_args.kwargs["refund_id"] == (4 if rest == 30 else None)


def test_the_added_share_and_its_place_move_to_the_new_case(monkeypatch):
    opened = _setup(monkeypatch)
    old = NS(seat_id=11, amount=D(40), kind="seat_cancelled", created_at=WHEN - timedelta(hours=1))
    new = NS(seat_id=12, amount=D(20), kind="seat_cancelled", created_at=WHEN + timedelta(hours=1))
    case = _case(due=60, at_release=40, shares=[{"share": "40"}, {"share": "20"}], dues=[old, new])

    cases_module.approve_released_cases([case], NS(pk=3, amount=D(40)), actor=None)

    assert case.due_amount == 40 and case.policy_snapshot["shares"] == [{"share": "40"}]
    assert opened.call_args.kwargs["policy_snapshot"] == {"shares": [{"share": "20"}], "places": [[12, "20", False]]}


def test_the_new_case_counts_the_place_that_stayed_on_the_closed_one():
    paid = NS(pk=5, status="approved", refund_id=1, due_amount=D(40), policy_snapshot={},
              event_order_dues=NS(all=lambda: [NS(seat_id=11, amount=D(40), kind="seat_cancelled"),
                                              NS(seat_id=12, amount=D(20), kind="seat_cancelled")]))
    rest = NS(pk=6, status="open", refund_id=None, due_amount=D(20), event_order_dues=NS(all=lambda: []),
              policy_snapshot={"shares": [], "places": [[12, "20", False]]})
    refund = NS(pk=1, amount=D(40), status="succeeded", amends_id=None, capture_payment_key="")

    back = tally([refund], [paid, rest], {}, {})

    assert (back.of(11), back.of(12), back.unknown) == (D(40), D(20), 0)
