from decimal import Decimal

import pytest

from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models_ledger_entries import LedgerEntry
from apps.procurement.models import ToBuyItem
from tests.procurement.test_mark_bought import space_with, url
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(("currency", "amount", "unit_cost"), [("jpy", "5", "3"), ("usd", "2.01", "1.01")])
def test_mark_bought_rounds_unit_cost_half_up_to_currency_precision(currency, amount, unit_cost):
    space = space_with("fp-e-unit-cost")
    buyer = make_member("fp-e-buyer", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Clamp", quantity=2)

    response = authenticated_client(buyer).post(url(item), {
        "currency": currency, "amount": amount, "method": "cash",
    }, format="json")

    assert response.status_code == 200, response.content
    item.refresh_from_db()
    assert item.status == ToBuyItem.Status.RECEIVED
    assert item.actual_unit_cost == Decimal(unit_cost)
    entry = LedgerEntry.objects.get(source_kind="procurement.to_buy", source_id=str(item.pk))
    assert (entry.currency, entry.amount) == (currency, Decimal(amount))
