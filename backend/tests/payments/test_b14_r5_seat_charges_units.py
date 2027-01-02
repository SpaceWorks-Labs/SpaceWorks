"""B14 r5 (decision 2338): a price drop goes back on each charge that took money for the seat, to the
person who paid it, never above the seat's part or the charge's balance; the rest stays an open item."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import place_money, quote_currency
from apps.events.models import EventRegistration
from apps.payments.models import Payment
from apps.payments.price_drop import find_tickets, hook, open_items, preview, seat_charges, shares


class Rows(list):
    def filter(self, **_):
        return self

    def select_related(self, *_):
        return self

    def order_by(self, *_):
        return self


def charge(pk, amount, *, shares_given=(), status=Payment.Status.PAID_ONLINE, currency="usd"):
    case = SimpleNamespace(status="open", due_amount=Decimal(0), policy_snapshot={"shares": list(shares_given)})
    cases = [case] if shares_given else []
    return SimpleNamespace(pk=pk, amount=Decimal(amount), currency=currency, status=status, subject_label="Class",
                           pricing_snapshot={}, refund_cases=SimpleNamespace(all=lambda: cases))


def drop(monkeypatch, *, first, changes=(), downgraded=0, now, hand=None, kept=None, balance=None, listed="100"):
    """The real finder for one seat; only what it reads from the database is given."""
    hand, balance = hand or {}, balance or {}
    seat = SimpleNamespace(line=SimpleNamespace(kind="ticket", unit_amount=Decimal(listed), ticket_type_id=1))
    registration = SimpleNamespace(pk=9, order_seat=seat, ticket_type_id=1,
                                   event=SimpleNamespace(makerspace_id=1))
    monkeypatch.setattr(EventRegistration, "objects", Rows([registration]))
    monkeypatch.setattr(quote_currency, "space_currency", lambda makerspace: "USD")
    charges, back = [], Decimal(downgraded)
    for payment, part, _own in [first, *reversed(changes)]:
        if payment is None or payment.status not in ("paid_online", "paid_offline"):
            continue
        offered = sum((Decimal(share["share"]) for case in payment.refund_cases.all()
                       for share in case.policy_snapshot["shares"]), Decimal(0))
        cheaper, back = min(back, part), back - min(back, part)
        charges.append(place_money.ChargeMoney(
            payment=payment, payer_id=1, paid=part, price=part, case=cheaper + offered,
            hand=Decimal(hand.get(payment.pk, 0)),
            open=Decimal((kept or {}).get(payment.pk, {}).get("recorded", 0))))
    monkeypatch.setattr(place_money, "place_money", lambda *a, **k: charges)
    monkeypatch.setattr(seat_charges, "type_change_paid", lambda row: bool(changes))
    monkeypatch.setattr(shares, "refundable_balance",
                        lambda payment: Decimal(balance.get(payment.pk, payment.amount)))
    return find_tickets.find_tickets(SimpleNamespace(
        starts_at=timezone.now() + timedelta(days=2), payment_amount=Decimal(now), makerspace=1, title="Class",
        timezone_name="UTC"))


def split(found):
    return ([(row.payment.pk, row.difference) for row in found if not row.uncovered],
            [(row.payment.pk, row.difference) for row in found if row.uncovered])


def ana_and_ben():
    """Ana paid 300 for three tickets; Ben took one and paid 200 more to change it."""
    return (charge(1, "300"), Decimal(100), False), (charge(2, "200"), Decimal(200), True)


def test_each_payer_gets_back_what_they_paid(monkeypatch):
    first, change = ana_and_ben()
    found = drop(monkeypatch, first=first, changes=[change], now="90")
    assert split(found) == ([(2, Decimal(200)), (1, Decimal(10))], [])


def test_a_smaller_drop_goes_to_the_newest_payer_only(monkeypatch):
    first, change = ana_and_ben()
    assert split(drop(monkeypatch, first=first, changes=[change], now="250")) == ([(2, Decimal(50))], [])


@pytest.mark.parametrize("first_payment", [None, charge(1, "100", status=Payment.Status.WAIVED)])
def test_a_free_or_waived_first_ticket_does_not_hide_the_paid_change(monkeypatch, first_payment):
    found = drop(monkeypatch, first=(first_payment, Decimal(0 if first_payment is None else 100), True),
                 changes=[(charge(2, "300"), Decimal(300), True)], now="100")
    assert split(found) == ([(2, Decimal(200))], [])


def test_money_already_returned_is_neither_offered_nor_reported(monkeypatch):
    found = drop(monkeypatch, first=(charge(1, "300"), Decimal(300), True), downgraded=200,
                 hand={1: 100}, now="80")
    assert found == []


def test_a_refund_by_hand_counts_against_the_seat(monkeypatch):
    first, change = ana_and_ben()
    found = drop(monkeypatch, first=first, changes=[change], hand={2: 110}, balance={2: 90}, now="90")
    assert split(found) == ([(2, Decimal(90)), (1, Decimal(10))], [])


def test_offers_already_made_on_both_charges_are_not_made_again(monkeypatch):
    def share(amount):
        return {"item": "registration:9", "source": "price_drop", "share": amount, "after": "90"}

    found = drop(monkeypatch, first=(charge(1, "300", shares_given=[share("10")]), Decimal(100), False),
                 changes=[(charge(2, "200", shares_given=[share("200")]), Decimal(200), True)], now="90")
    assert found == []


@pytest.mark.parametrize("changes, downgraded, now, owed", [
    ((), 50, "80", []),  # back to the first type at 50: raising it to 80 is no drop
    ((50,), 0, "80", [(2, Decimal(50)), (1, Decimal(20))]),  # it had gone up to 150 before the change back
])
def test_a_seat_that_changed_there_and_back_is_measured_from_what_it_paid(monkeypatch, changes, downgraded, now, owed):
    found = drop(monkeypatch, first=(charge(1, "100"), Decimal(100), True), downgraded=downgraded, now=now,
                 changes=[(charge(2, str(part)), Decimal(part), True) for part in changes])
    assert split(found) == (owed, [])


def test_what_a_charge_cannot_carry_stays_open_once(monkeypatch):
    first = (charge(1, "300"), Decimal(100), False)
    assert split(drop(monkeypatch, first=first, balance={1: 15}, now="60")) == ([(1, Decimal(15))], [(1, Decimal(25))])
    kept = {1: {"recorded": Decimal(25), "settled": Decimal(0), "since": timezone.now()}}
    again = drop(monkeypatch, first=(charge(1, "300", shares_given=[
        {"item": "registration:9", "source": "price_drop", "share": "15", "after": "60"}]), Decimal(100), False),
                 balance={1: 0}, kept=kept, now="60")
    assert again == []


def test_a_save_records_the_left_over_and_a_preview_names_it(monkeypatch):
    offer = SimpleNamespace(uncovered=False, payment=charge(1, "300"), item_id=9)
    left = SimpleNamespace(uncovered=True, payment=charge(1, "300"), item_id=9, item_type="registration",
                           label="Class", difference=Decimal(25))
    recorded, opened = [], []
    monkeypatch.setattr(hook, "feature_enabled", lambda *a: True)
    monkeypatch.setattr(hook, "require_refunds_for_everyone", lambda *a: None)
    monkeypatch.setattr(hook, "open_share", lambda affected, **_: opened.append(affected) or SimpleNamespace(pk=3))
    monkeypatch.setattr(hook.open_items, "record", lambda *a: recorded.append(a[-1]))
    monkeypatch.setattr(hook.audit, "record", lambda *a, **k: None)
    hook.on_price_change(None, SimpleNamespace(pk=1), "events", target=None, find=lambda: [offer, left])
    assert (opened, recorded) == ([offer], [Decimal(25)])

    collector = preview.Collector()
    token = preview._ACTIVE.set(collector)
    try:
        hook.on_price_change(None, SimpleNamespace(pk=1), "events", target=None, find=lambda: [left])
    finally:
        preview._ACTIVE.reset(token)
    assert collector.items == []
    assert [row["amount"] for row in collector.report()["not_covered"]["items"]] == ["25"]


def test_an_open_item_is_less_what_was_settled_and_refunded_by_hand(monkeypatch):
    start = timezone.now()

    def row(action, amount, hour):
        return SimpleNamespace(action=action, created_at=start + timedelta(hours=hour),
                               meta={"registration_id": 9, "payment_id": 1, "amount": amount})

    rows = [row(open_items.RECORDED, "25", 0), row(open_items.SETTLED, "5", 2)]
    monkeypatch.setattr(open_items, "_rows", lambda *a, **k: rows)
    monkeypatch.setattr(open_items.Payment, "objects",
                        SimpleNamespace(filter=lambda **_: [charge(1, "300")]))
    monkeypatch.setattr("apps.payments.refund_case_money.free_to_give", lambda _payment: Decimal(300))
    monkeypatch.setattr(open_items, "place_refunds", lambda *a: [(start + timedelta(hours=1), Decimal(8))])
    assert [item["amount"] for item in open_items.open_items(1)] == ["12"]
    monkeypatch.setattr(open_items, "place_refunds", lambda *a: [(start + timedelta(hours=1), Decimal(20))])
    assert open_items.open_items(1) == []
