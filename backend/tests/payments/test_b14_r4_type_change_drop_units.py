"""B14 r4 F1 without a database: after a ticket type change the drop is measured from what the
guest paid for the type held now, never from the list price of the type bought first."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import place_money, quote_currency
from apps.events.models import EventRegistration
from apps.payments.price_drop import find_tickets, seat_charges, shares

FIRST, HELD = 1, 2


class Rows(list):
    def filter(self, **_):
        return self

    def select_related(self, *_):
        return self

    def order_by(self, *_):
        return self


def drop(monkeypatch, *, listed, paid, now, held=HELD, charged="", refundable="", earlier=(), seat=False):
    """`listed` is the list price of the type bought first; `paid` what the seat holds now. More
    than `listed` was taken by a change order, less was given back by a change down (decision 2338)."""
    listed_amount, paid_amount = Decimal(charged or listed), Decimal(paid)
    cases = [SimpleNamespace(status="approved", due_amount=Decimal(0),
                             policy_snapshot={"shares": list(earlier)})]

    def charge(pk, amount, rows=()):
        return SimpleNamespace(pk=pk, currency="usd", amount=Decimal(amount), status="paid_online",
                               pricing_snapshot={"lines": [{"unit_amount": listed,
                                                            "detail": {"ticket_type_id": FIRST}}]},
                               refund_cases=SimpleNamespace(all=lambda: list(rows)))

    payment = charge(4, listed_amount, cases)
    registration = SimpleNamespace(pk=9, ticket_type_id=held, event=SimpleNamespace(makerspace_id=1))
    if seat:  # a group order: the seat's own order line says what was bought first
        payment.pricing_snapshot = {}
        registration.order_seat = SimpleNamespace(
            line=SimpleNamespace(kind="ticket", ticket_type_id=FIRST, unit_amount=Decimal(listed)))
    offered = sum(Decimal(row["share"]) for row in earlier)
    more = paid_amount + offered - listed_amount
    changes = [(charge(5, more), more, True)] if more > 0 else []
    def money(charged_on, part, case=Decimal(0)):
        return place_money.ChargeMoney(payment=charged_on, payer_id=1, paid=part, price=part, case=case)

    charges = [money(payment, listed_amount, max(-more, Decimal(0)) + offered),
               *(money(row, part) for row, part, _own in changes)]
    monkeypatch.setattr(place_money, "place_money", lambda *a, **k: charges)
    monkeypatch.setattr(seat_charges, "type_change_paid", lambda row: bool(changes))
    monkeypatch.setattr(EventRegistration, "objects", Rows([registration]))
    monkeypatch.setattr(quote_currency, "space_currency", lambda makerspace: "usd")
    monkeypatch.setattr(shares, "refundable_balance", lambda row: Decimal(refundable) if refundable and row.pk == 4 else row.amount)
    found = find_tickets.find_tickets(SimpleNamespace(
        starts_at=timezone.now() + timedelta(days=2), payment_amount=Decimal(now), makerspace=1, title="Class",
        timezone_name="UTC"))
    return [row.difference for row in found if not row.uncovered]


@pytest.mark.parametrize("seat", [False, True])
@pytest.mark.parametrize("listed, paid, now, refundable, owed", [
    ("300", "100", "80", "100", ["20.00"]),    # changed down, then a drop
    ("300", "100", "120", "100", []),          # changed down, then a rise
    ("100", "300", "250", "100", ["50.00"]),   # changed up, then a drop
    ("100", "300", "90", "100", ["200.00", "10.00"]),  # each charge gives back what it took (decision 2338)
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


def test_what_the_change_order_took_is_offered_on_its_own_charge(monkeypatch):
    # Decision 2338: it was only named as not covered; now the person who paid it gets it back.
    assert drop(monkeypatch, listed="100", paid="300", now="90") == [Decimal("200.00"), Decimal("10.00")]
