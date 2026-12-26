"""B14 r3 F1 without a database: a paid ticket in another currency is never compared with today's price."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import place_money, quote_currency
from apps.events.models import EventRegistration
from apps.payments.price_drop import find_tickets, preview, seat_charges, shares


class Rows(list):
    def filter(self, **_):
        return self

    def select_related(self, *_):
        return self

    def order_by(self, *_):
        return self


def find(monkeypatch, *, paid_in, space, paid, now):
    payment = SimpleNamespace(pk=4, currency=paid_in, amount=Decimal(paid), status="paid_online",
                              pricing_snapshot={"lines": [{"unit_amount": paid}]},
                              refund_cases=SimpleNamespace(all=lambda: []))
    monkeypatch.setattr(EventRegistration, "objects", Rows([SimpleNamespace(pk=9, ticket_type_id=None,
                                                              event=SimpleNamespace(makerspace_id=1))]))
    monkeypatch.setattr(place_money, "place_money", lambda *a, **k: [place_money.ChargeMoney(
        payment=payment, payer_id=1, paid=payment.amount, price=payment.amount)])
    monkeypatch.setattr(seat_charges, "type_change_paid", lambda row: False)
    monkeypatch.setattr(quote_currency, "space_currency", lambda makerspace: space)
    monkeypatch.setattr(shares, "refundable_balance", lambda row: row.amount)
    collector = preview.Collector()
    token = preview._ACTIVE.set(collector)
    try:
        found = find_tickets.find_tickets(SimpleNamespace(
            starts_at=timezone.now() + timedelta(days=2), payment_amount=Decimal(now), makerspace=1, title="Class",
            timezone_name="UTC"))
    finally:
        preview._ACTIVE.reset(token)
    return found, collector.report()["other_currency"]


@pytest.mark.parametrize("paid_in, space, paid, now", [
    ("inr", "usd", "500", "6"), ("jpy", "kwd", "500", "3.250"), ("kwd", "jpy", "5.000", "1"),
])
def test_no_refund_is_worked_out_across_two_currencies(monkeypatch, paid_in, space, paid, now):
    found, other = find(monkeypatch, paid_in=paid_in, space=space, paid=paid, now=now)
    assert found == []
    assert (other["count"], other["currencies"]) == (1, [paid_in])
    assert other["items"] == [{"item_type": "registration", "item_id": 9, "label": "Class", "payment_id": 4,
                               "currency": paid_in, "amount": paid}]


@pytest.mark.parametrize("currency, paid, now, owed", [
    ("usd", "10.00", "6", "4.00"), ("jpy", "500", "301", "199"), ("kwd", "5.000", "3.250", "1.750"),
])
def test_a_drop_in_the_same_currency_is_still_found(monkeypatch, currency, paid, now, owed):
    found, other = find(monkeypatch, paid_in=currency, space=currency.upper(), paid=paid, now=now)
    assert [row.difference for row in found] == [Decimal(owed)]
    assert other == {"count": 0, "items": [], "currencies": []}
