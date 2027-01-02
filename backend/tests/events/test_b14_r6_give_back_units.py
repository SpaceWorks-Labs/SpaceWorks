"""backend-B14-r6 F1 to F3 and B25-r9 F1, F2: what one place gives back over its charges. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import orders_give_back as give_back
from apps.events.orders_pricing import _as_price
from apps.events.place_money import ChargeMoney
from apps.payments.price_drop import shares


def payment(pk, currency="usd", tax=None):
    return NS(pk=pk, currency=currency, tax_snapshot=tax, refund_cases=NS(all=lambda: []))


def charge(pk, paid, price=None, **money):
    paid = D(paid)
    return ChargeMoney(payment=payment(pk), payer_id=pk, paid=paid, price=D(price or paid),
                       **{key: D(value) for key, value in money.items()})


def cheaper(monkeypatch, charges, difference):
    opened = []
    monkeypatch.setattr(give_back, "place_money", lambda *a, **k: charges)
    monkeypatch.setattr(give_back, "_open", lambda on, _reg, amount, **_: opened.append((on.payment.pk, amount)))
    give_back.cheaper_ticket(NS(pk=9), D(difference), actor=None)
    return opened


@pytest.mark.parametrize(("charges", "difference", "given"), [
    ([charge(1, 100), charge(2, 200)], 200, [(2, 200)]),  # Ben's change goes back to Ben
    ([charge(1, 100), charge(2, 200)], 250, [(2, 200), (1, 50)]),
    ([charge(2, 200)], 200, [(2, 200)]),  # the first ticket was free or waived
    ([charge(1, 100), charge(2, 200, declined=200)], 200, [(1, 100)]),  # declined money is not offered again
    ([charge(1, 118, price=100)], 50, [(1, 59)]),  # tax on top goes back with the price
])
def test_a_cheaper_ticket_gives_back_newest_change_first(monkeypatch, charges, difference, given):
    assert cheaper(monkeypatch, charges, difference) == [(pk, D(value)) for pk, value in given]


def cancelled(charges, fraction=1, fee=0):
    due = sum(row.cost for row in charges) * D(str(fraction)) - D(fee)
    return [(row.payment.pk, amount) for row, amount in
            give_back.cancellation_shares(charges, due, D(str(fraction)))]


@pytest.mark.parametrize(("charges", "owed"), [
    ([charge(1, 100), charge(2, 200)], [(2, 200), (1, 100)]),  # each payer gets their own back
    ([charge(1, 100, hand=100)], []),
    ([charge(1, 100, case=20)], [(1, 80)]),
    ([charge(1, 100, case=50), charge(2, 0)], [(1, 50)]),
    ([charge(1, 10, hand=10)], []),  # a pass date already paid back
    ([charge(1, 100, declined=20)], [(1, 100)]),  # a declined drop did not go back
])
def test_a_cancelled_place_owes_only_the_rest(charges, owed):
    assert cancelled(charges) == [(pk, D(value)) for pk, value in owed]


def test_the_policy_share_takes_the_fee_once_and_what_already_went_back():
    both = [charge(1, 100), charge(2, 200)]
    assert cancelled(both, fee=10) == [(2, D(200)), (1, D(90))]
    assert cancelled([charge(1, 100, case=20)], fraction="0.5") == [(1, D(30))]
    # Decision 2377: money that lowered the price comes off before the percentage (80 at 50%).
    assert cancelled([charge(1, 100, case=20, lowered=20)], fraction="0.5") == [(1, D(40))]
    assert cancelled([charge(1, 100, open=20, lowered=20)], fraction="0.5") == [(1, D(40))]
    assert cancelled([charge(1, 100), charge(2, 200, case=200, lowered=200)], fraction="0.5") == [(1, D(50))]


def test_returned_money_counts_against_a_price_without_its_tax():
    tax = {"inclusive": False, "entered_amount": "100", "figures": {"gross": "118", "taxable": "100"}}
    assert _as_price(payment(1, tax=tax), D(100), D("59")) == D("50.00")
    assert _as_price(payment(2), D(200), D("80")) == D("80")


def test_a_later_drop_owes_only_the_rest_and_a_rise_nothing():
    """A ticket at 100, 10 paid by hand, then 80 and 60; and 100, 80, 90, 80."""
    on = payment(1)
    owed = lambda after, back: shares.by_unit(on, "registration:9", before=D(100), after=D(after), paid=D(100), back=D(back))
    assert owed(80, 10)[1] == D(10)
    assert owed(60, 20)[1] == D(20)
    assert owed(90, 20) is None
    assert owed(80, 20) is None
    assert shares.by_unit(on, "registration:9", before=D(100), after=D(80), paid=D(118))[1] == D("23.60")
