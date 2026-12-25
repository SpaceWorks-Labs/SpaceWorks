"""backend-B25-r8 F4: what was paid and what went back are in the same money. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import place_money as module


@pytest.mark.parametrize(("inclusive", "gross", "paid"), [(False, "118.00", "118.00"), (True, "100.00", "100.00")])
def test_tax_added_on_top_is_inside_what_was_paid(inclusive, gross, paid):
    payment = NS(currency="inr", tax_snapshot={"inclusive": inclusive, "entered_amount": "100.00",
                                               "figures": {"gross": gross, "taxable": "84.75"}})

    charged = module._as_charged(payment, D(100))
    charge = module.ChargeMoney(payment=payment, payer_id=1, paid=charged, price=D(100), case=D(59))

    assert (charge.paid, charge.returned, charge.left) == (D(paid), 59, D(paid) - 59)
