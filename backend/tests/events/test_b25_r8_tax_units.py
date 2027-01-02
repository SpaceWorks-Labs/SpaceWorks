"""backend-B25-r8 F4: what was paid and what went back are in the same money. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import place_money as module


@pytest.mark.parametrize(("inclusive", "gross", "paid"), [(False, "118.00", "118.00"), (True, "100.00", "100.00")])
def test_tax_added_on_top_is_inside_what_was_paid(inclusive, gross, paid):
    payment = NS(currency="inr", tax_snapshot={"inclusive": inclusive, "entered_amount": "100.00",
                                               "figures": {"gross": gross, "taxable": "84.75"}})

    charged = module.as_charged(payment, D(100))
    charge = module.ChargeMoney(payment=payment, payer_id=1, paid=charged, price=D(100), case=D(59))

    assert (charge.paid, charge.returned, charge.left) == (D(paid), 59, D(paid) - 59)


@pytest.mark.parametrize(("refunded", "gone", "still_owed"), [("100.00", False, "18.00"), ("118.00", True, "0")])
def test_a_place_is_paid_back_only_when_its_tax_went_back_too(monkeypatch, refunded, gone, still_owed):
    """journeys-leads-2 r3 L5: 100 plus 18 tax on top; 100 returned leaves the tax still to go back."""
    from apps.events import orders_money_back, orders_settlement

    monkeypatch.setattr(orders_settlement, "place_share", lambda *_: D("100.00"))
    payment = NS(currency="inr", amount=D("118.00"), tax_snapshot={
        "inclusive": False, "entered_amount": "100.00", "figures": {"gross": "118.00", "taxable": "100.00"}})
    seats = NS(select_related=lambda *_: [NS(pk=1, status="claimed", order=NS(kind="tickets"))])
    back = NS(of=lambda _pk: D(refunded), unknown=D(0), no_place=D(0), lowered=lambda _pk: D(0))
    shares, void = orders_money_back._shares(NS(seats=seats), payment)

    assert shares == {1: D("118.00")}
    assert orders_money_back.place_is_back(1, back, shares, void, D(0), partly=False) is gone
    assert orders_money_back.owed(1, back, shares, void, total=payment.amount,
                                  balance=payment.amount - D(refunded), waiting=D(0)) == D(still_owed)
