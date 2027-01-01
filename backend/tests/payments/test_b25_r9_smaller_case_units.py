"""backend-B25-r9 L1 and O1: a smaller refund case waits, the desk pays directly. No database.

The rule stands in the ledger, so it holds for every kind of charge, online and offline."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.payments import refund_places, refund_policy, services_refunds, services_refunds_offline
from apps.payments.exceptions_refunds import RefundCaseConflict
from apps.payments.models import Payment, Refund, RefundCase

RECEIPT = {"method": "cash", "reference": "R1", "refunded_at": "2026-12-01T10:00:00Z"}


class Passed(Exception):
    """The check let the refund through."""


def _world(monkeypatch, *, due, balance=200, subject="booking", status="paid_online"):
    case = None if due is None else NS(pk=7, due_amount=D(due))
    asked = []
    monkeypatch.setattr(RefundCase, "objects", NS(filter=lambda **kw: asked.append(kw) or NS(
        order_by=lambda *_: NS(first=lambda: case))))
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda _payment, **_more: D(balance))
    payment = NS(pk=1, subject_type=subject, subject_id=1, makerspace_id=1, currency="usd", amount=D(200),
                 status=status, refunds=NS(filter=lambda **_: NS(first=lambda: None)))
    rows = NS(select_related=lambda *_: NS(get=lambda **_: payment, filter=lambda **_: NS(first=lambda: payment)))
    for module in (services_refunds, services_refunds_offline):
        monkeypatch.setattr(module, "require_payer_in_scope", lambda *_: None)
    monkeypatch.setattr(services_refunds, "lock_makerspaces", create_autospec(services_refunds.lock_makerspaces, return_value=None))
    monkeypatch.setattr(services_refunds.transaction, "atomic", lambda *_: nullcontext())
    monkeypatch.setattr(Payment, "objects", NS(select_for_update=lambda **_: rows))
    monkeypatch.setattr(services_refunds_offline, "lock_makerspace_rows",
                        create_autospec(services_refunds_offline.lock_makerspace_rows, side_effect=lambda *_a, **_k: NS(values_list=lambda *_x, **_y: [])))
    monkeypatch.setattr(services_refunds_offline, "offline_refund_queryset", lambda *_: NS(
        select_for_update=lambda **_: rows))
    monkeypatch.setattr(services_refunds_offline.rbac, "can", lambda *_: True)
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda *_a, **_k: D(200 - balance)))

    def places(*_args, **_kwargs):
        raise Passed
    monkeypatch.setattr(refund_places, "places_for", places)
    monkeypatch.setattr(services_refunds_offline, "places_for", places)
    return payment, asked


def _online(payment, amount, **more):
    services_refunds._open_refund(payment, amount=D(amount), reason="", actor=NS(pk=3), **more)


def _offline(payment, amount, **more):
    payment.status = "paid_offline"
    services_refunds_offline.record_offline_refund.__wrapped__(
        payment, amount=D(amount), reason="", receipt=RECEIPT, actor=NS(pk=3), **more)


@pytest.mark.parametrize("pay", [_online, _offline])
@pytest.mark.parametrize("subject", Payment.SubjectType.values)
def test_a_part_refund_is_refused_while_a_smaller_case_waits(monkeypatch, subject, pay):
    """200 paid, 100 waits. 100 by hand and then the approval would be 200 back where 100 is owed."""
    payment, asked = _world(monkeypatch, due=100, subject=subject)

    with pytest.raises(RefundCaseConflict) as refused:
        pay(payment, 100)

    assert (refused.value.detail["code"], str(refused.value.detail["case_id"])) == ("refund_waiting_for_place", "7")
    assert "100 USD" in str(refused.value.detail["detail"])
    assert asked[0]["separate_capture"] is False and set(asked[0]["status__in"]) == set(RefundCase.ACTIVE_STATUSES)


@pytest.mark.parametrize("pay", [_online, _offline])
def test_money_said_to_be_for_no_place_is_asked_too(monkeypatch, pay):
    payment, _asked = _world(monkeypatch, due=100, subject="event_order")

    with pytest.raises(RefundCaseConflict):
        pay(payment, 100, seat_ids=[])


@pytest.mark.parametrize("pay", [_online, _offline])
@pytest.mark.parametrize(("due", "amount", "seat_ids"), [
    (None, 100, None),   # nothing waits
    (100, 200, None),    # all that is left: the case is closed with it
    (200, 100, None),    # the case is for all that is left: its approval pays the other 100
    (100, 100, [11]),    # a place is named: the order asks whether this place's money waits
])
def test_a_refund_that_cannot_pay_twice_goes_through(monkeypatch, due, amount, seat_ids, pay):
    payment, _asked = _world(monkeypatch, due=due, subject="event_order" if seat_ids else "booking")

    with pytest.raises(Passed):
        pay(payment, amount, seat_ids=seat_ids)


@pytest.mark.parametrize("pay", [_online, _offline])
@pytest.mark.parametrize("subject", ["booking", "event_registration", "makerspace_membership"])
def test_place_names_change_nothing_on_a_charge_without_places(monkeypatch, subject, pay):
    payment, _asked = _world(monkeypatch, due=100, subject=subject)

    with pytest.raises(RefundCaseConflict):
        pay(payment, 100, seat_ids=[11])
