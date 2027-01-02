"""The refund and re-pricing calculators, on stand-ins: what goes back never passes what is owed or what is left."""
from datetime import datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from rest_framework import serializers

from apps.events import orders_give_back, orders_pricing, orders_settlement, place_money, views_registration_requote
from apps.payments import refund_case_sweeper, refund_policy, refund_reversal, services_refund_cases
from apps.payments.donations import services as donation_services, sponsors
from apps.payments.price_drop import find_tickets, open_items

pytestmark = [pytest.mark.area_payments]
USD, JPY = NS(pk=1, currency="usd", tax_snapshot=None), NS(pk=2, currency="jpy", tax_snapshot=None)


def charge(payment=USD, **values):
    row = {"payment": payment, "cost": D(10), "given": D(0), "left": D(10), "open": D(0), "unsure": D(0),
           "offerable": D(10), "price": D(10), "paid": D(10), **values}
    return NS(**row)


def test_cancellation_shares_stop_at_what_is_due_and_what_each_charge_has_left():
    old, new = charge(), charge(cost=D(5), left=D(5))
    assert orders_give_back.cancellation_shares([old, new], D("7.50"), D("0.5")) == [(new, D("2.50")), (old, D("5.00"))]
    # A fee already taken off `due` comes off the oldest charge.
    assert orders_give_back.cancellation_shares([old, new], D("6"), D("0.5")) == [(new, D("2.50")), (old, D("3.50"))]
    # Money given back or waiting in an open case is not offered twice.
    given = charge(given=D(3), left=D(7), open=D(6))
    assert orders_give_back.cancellation_shares([given], D(10), D(1)) == [(given, D(1))]
    assert orders_give_back.cancellation_shares([charge(JPY, cost=D(5))], D(10), D("0.5"))[0][1] == D(2)


def test_a_cheaper_ticket_gives_the_difference_with_its_tax_and_never_more_than_is_left(monkeypatch):
    opened, unsure = [], []
    monkeypatch.setattr(orders_give_back, "_open", lambda row, registration, amount, **_: opened.append(amount) or amount)
    monkeypatch.setattr(open_items, "record", lambda actor, space, pk, payment, amount: unsure.append(amount))
    registration = NS(pk=1, event=NS(makerspace=None))

    def give(difference, *charges):
        opened.clear(), unsure.clear()
        monkeypatch.setattr(orders_give_back, "place_money", lambda _, **_more: list(charges))
        orders_give_back.cheaper_ticket(registration, difference, actor=None)
        return list(opened), list(unsure)

    assert give("4", charge()) == ([D("4.00")], [])
    assert give("4", charge(paid=D(12), offerable=D(12))) == ([D("4.80")], [])  # 20% tax was added on top
    assert give("15", charge(), charge(offerable=D(6))) == ([D("6.00"), D("9.00")], [])  # the newest charge first
    assert give("8", charge(offerable=D(5), unsure=D(5))) == ([D("5.00")], [D("3.00")])  # staff check the unsure part
    assert give("8", charge(offerable=D(0))) == ([], [])


def test_a_price_and_its_charge_convert_both_ways_with_added_tax_only():
    added = NS(currency="usd", tax_snapshot={"figures": {"taxable": "10.00", "gross": "12.00"}})
    assert place_money.as_charged(added, D(5)) == D("6.00")
    assert orders_pricing._as_price(added, D(5), D("6.00")) == D("5.00")
    included = NS(currency="usd", tax_snapshot={"inclusive": True, "figures": {"taxable": "10.00", "gross": "12.00"}})
    for payment in (USD, included):
        assert place_money.as_charged(payment, D(5)) == D(5)
        assert orders_pricing._as_price(payment, D(5), D(3)) == D(3)
    yen = NS(currency="jpy", tax_snapshot={"figures": {"taxable": "10", "gross": "11"}})
    assert place_money.as_charged(yen, D(5)) == D(5)  # 5.5 is rounded down, never up


def test_the_places_of_a_series_pass_add_up_to_what_was_paid():
    seats = [NS(pk=pk) for pk in (1, 2, 3)]
    order = NS(kind="pass", total=D(10), currency="usd", seats=NS(
        count=lambda: 3, filter=lambda pk__gt: NS(exists=lambda: any(seat.pk > pk__gt for seat in seats))))
    line = NS(quantity=3, seats_per_unit=1, line_total=D(10), order=order)
    shares = [orders_settlement.place_share(NS(pk=seat.pk, order=order, line=line), None) for seat in seats]
    assert shares == [D("3.33"), D("3.33"), D("3.34")] and sum(shares) == order.total


@pytest.mark.parametrize("currency,amount", [("jpy", "0.50"), ("usd", "1.005")])
def test_a_new_price_or_sponsor_charge_no_payment_can_carry_is_refused(monkeypatch, currency, amount):
    monkeypatch.setattr(views_registration_requote, "_manageable_registration", lambda *_: NS(event=NS(makerspace=None)))
    monkeypatch.setattr(views_registration_requote, "space_currency", lambda _: currency)
    monkeypatch.setattr(views_registration_requote, "requote_registration", lambda *_, **__: pytest.fail("it was priced"))
    with pytest.raises(serializers.ValidationError) as refused:
        views_registration_requote.EventRegistrationRequoteView().post(NS(user=None, data={"amount": amount}), 1)
    assert set(refused.value.detail) == {"amount"}

    sponsor = NS(pk=1, makerspace_id=1, archived_at=None, name="Sponsor")
    rows = NS(select_for_update=lambda: NS(get=lambda pk: sponsor))
    monkeypatch.setattr(sponsors, "require_fundraising_locked", lambda *_, **__: NS(pk=1))
    monkeypatch.setattr(sponsors, "Sponsor", NS(objects=rows))
    monkeypatch.setattr(sponsors, "booked_before", lambda *_, **__: (None, {}))
    monkeypatch.setattr(donation_services, "space_currency", lambda _: currency)
    with pytest.raises(sponsors.DonationRefused) as declined:
        sponsors.raise_charge.__wrapped__(sponsor, actor=None, amount=D(amount))  # without its transaction
    assert "amount_invalid" in str(vars(declined.value)) + str(getattr(declined.value, "detail", ""))


def test_price_drop_offers_split_over_the_charges_and_name_the_part_nobody_can_pay(monkeypatch):
    monkeypatch.setattr(find_tickets, "available", lambda payment: D(4) if payment is USD else D(100))
    event = NS(title="Fair", starts_at=None, timezone_name="UTC")
    used = {}
    found = find_tickets._offers(event, NS(pk=9), [charge(left=D(6)), charge(JPY, left=D(5))],
                                 baseline=D(20), after=D(10), owed=D(10), used=used)
    assert [(row.payment.currency, row.difference, row.uncovered) for row in found] == [
        ("usd", D("4.00"), False), ("usd", D("2.00"), True), ("jpy", D(4), False)]
    assert sum(row.difference for row in found) == D(10) and used == {1: D("4.00"), 2: D(4)}


class Rows(list):
    """A query that ignores its filters: this test asks only which charges count."""
    def _same(self, *args, **kwargs):
        return self
    filter = exclude = order_by = values = _same

    def iterator(self):
        return iter(self)


def test_a_charge_with_nothing_left_uses_none_of_the_missed_admission_limit(monkeypatch):
    from apps.makerspaces.models import MembershipRequest

    balances = {1: D(0), 2: D("0.004"), 3: D(5), 4: D(7), 5: D(9)}
    monkeypatch.setattr(MembershipRequest, "objects", Rows())
    monkeypatch.setattr(refund_case_sweeper, "Payment", NS(
        objects=Rows(NS(pk=pk, currency="usd") for pk in balances), SubjectType=refund_case_sweeper.Payment.SubjectType))
    monkeypatch.setattr(refund_case_sweeper, "refundable_balance", lambda payment: balances[payment.pk])
    found = refund_case_sweeper.missed_admission_cases(None, since=datetime.now(timezone.utc), limit=2)
    assert [payment.pk for payment in found] == [3, 4]


@pytest.mark.parametrize("left,total", [("100", "15.00"), ("12.345", "12.34")])
def test_a_failed_refund_joins_the_open_case_up_to_what_is_left(monkeypatch, left, total):
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda _, **_more: D(left))
    monkeypatch.setattr(services_refund_cases, "record_case", lambda *_, **__: None)
    case = NS(due_amount=D(10), policy_snapshot={"shares": ["first"]}, save=lambda **_: None)
    refund_reversal._add_failed_amount(USD, case, NS(pk=8, amends_id=7, amount=D(5)), None)
    assert case.due_amount == D(total)
    assert case.policy_snapshot["shares"][0] == "first" and case.policy_snapshot["shares"][1]["share"] == "5"


@pytest.mark.parametrize("left,rest", [("100", "4.00"), ("2.505", "2.50"), ("0", None)])
def test_a_released_case_is_paid_for_its_own_part_and_the_later_part_stays_open(monkeypatch, left, rest):
    module, opened = services_refund_cases, []
    monkeypatch.setattr(module, "_added_since_release", lambda *_: D(4))
    monkeypatch.setattr(module, "refundable_balance", lambda _: D(left))
    monkeypatch.setattr(module, "case_dues", lambda _: [])
    monkeypatch.setattr(module, "record_case", lambda *_, **__: None)
    monkeypatch.setattr(module, "_open_rest", lambda case, owed, snapshot, later, *, actor: opened.append((owed, snapshot["shares"])))
    case = NS(payment=USD, due_amount=D(14), refund_id=None, policy_snapshot={"shares": ["paid", "later"]},
              released=({"shares": 1}, datetime.now(timezone.utc)), save=lambda **_: None)
    module.approve_released_cases([case], NS(pk=3), actor=None)
    assert case.due_amount == D(10) and case.policy_snapshot["shares"] == ["paid"]
    assert opened == ([(D(rest), ["later"])] if rest else [])
