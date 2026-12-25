"""B14 r4 F1 without a database: after a ticket type change the drop is measured from what the
guest paid for the type held now, never from the list price of the type bought first."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import orders_pricing, quote_currency
from apps.events.models import EventRegistration
from apps.payments.price_drop import find_tickets, shares

FIRST, HELD = 1, 2


class Rows(list):
    def filter(self, **_):
        return self

    def select_related(self, *_):
        return self

    def order_by(self, *_):
        return self


def drop(monkeypatch, *, listed, paid, now, held=HELD, charged="", refundable="", earlier=(), seat=False):
    """`listed` is the list price of the type bought first; `charged` what its charge took."""
    charged = Decimal(charged or listed)
    cases = [SimpleNamespace(policy_snapshot={"shares": list(earlier)})]
    payment = SimpleNamespace(pk=4, currency="usd", amount=charged, status="paid_online",
                              pricing_snapshot={"lines": [{"unit_amount": listed, "detail": {"ticket_type_id": FIRST}}]},
                              refund_cases=SimpleNamespace(all=lambda: cases))
    registration = SimpleNamespace(pk=9, ticket_type_id=held)
    if seat:  # a group order: the seat's own order line says what was bought first
        payment.pricing_snapshot = {}
        registration.order_seat = SimpleNamespace(
            line=SimpleNamespace(kind="ticket", ticket_type_id=FIRST, unit_amount=Decimal(listed)))
    monkeypatch.setattr(EventRegistration, "objects", Rows([registration]))
    monkeypatch.setattr(orders_pricing, "paid_ticket_price", lambda row: (Decimal(paid), payment))
    monkeypatch.setattr(quote_currency, "space_currency", lambda makerspace: "usd")
    monkeypatch.setattr(shares, "refundable_balance", lambda row: Decimal(refundable or row.amount))
    found = find_tickets.find_tickets(SimpleNamespace(
        starts_at=timezone.now() + timedelta(days=2), payment_amount=Decimal(now), makerspace=1, title="Class"))
    return [row.difference for row in found]


@pytest.mark.parametrize("seat", [False, True])
@pytest.mark.parametrize("listed, paid, now, refundable, owed", [
    ("300", "100", "80", "100", ["20.00"]),    # changed down, then a drop
    ("300", "100", "120", "100", []),          # changed down, then a rise
    ("100", "300", "250", "100", ["50.00"]),   # changed up, then a drop
    ("100", "300", "90", "100", ["100.00"]),   # capped at what the first charge can give back
])
def test_a_changed_seat_owes_what_it_paid_above_the_new_price(monkeypatch, seat, listed, paid, now, refundable, owed):
    found = drop(monkeypatch, listed=listed, paid=paid, now=now, refundable=refundable, seat=seat)
    assert found == [Decimal(value) for value in owed]


def test_a_second_drop_after_a_change_owes_only_the_further_difference(monkeypatch):
    first = {"item": "registration:9", "source": "price_drop", "after": "80", "share": "20"}
    found = drop(monkeypatch, listed="300", paid="80", now="60", refundable="80", earlier=[first])
    assert found == [Decimal("20.00")]


def test_an_unchanged_seat_with_a_promo_keeps_the_promos_share(monkeypatch):
    found = drop(monkeypatch, listed="100", paid="80", now="50", held=FIRST, charged="80")
    assert found == [Decimal("40.00")]


def test_what_the_change_order_took_is_reported_as_not_covered(monkeypatch):
    from apps.payments.price_drop import preview

    collector = preview.Collector()
    token = preview._ACTIVE.set(collector)
    try:
        drop(monkeypatch, listed="100", paid="300", now="90", refundable="100")
    finally:
        preview._ACTIVE.reset(token)
    not_covered = collector.report()["not_covered"]
    assert [(row["item_id"], row["amount"]) for row in not_covered["items"]] == [(9, "110.00")]
