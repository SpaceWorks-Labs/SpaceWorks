"""MONEY-EVT-B (decision 1226): a price override on an ARCHIVED item.

Contract (1226): archiving refuses only new money and new sales, so an archived inventory item's price card stays
editable: the PUT answers 200, the override is written, `pricing.override_set` is audited once, and the item stays
archived. The same call from the item's wrong area is still refused with the row untouched.
"""
import pytest

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.payments.models import PriceOverride
from tests.payments.pricing.helpers import client
from tests.payments.test_recover_money_pricing_1_0_0 import _code, _world
from tests.return_helpers import make_product

pytestmark = pytest.mark.django_db


def test_an_archived_items_override_is_still_set_by_its_manager_and_still_refused_to_the_wrong_area():
    world = _world("meb-po")
    space = world["space"]
    product = make_product(space)
    InventoryProduct.objects.filter(pk=product.pk).update(is_archived=True)
    url = f"/api/v1/admin/makerspace/{space.pk}/pricing/overrides/inventory_product/{product.pk}"
    body = {"component": "rental_per_day", "mode": "custom", "amount": "4.00"}
    audits = AuditLog.objects.filter(action="pricing.override_set").count()

    wrong_area = _code(client(world["families"]["machine_manager"]).put(url, body, format="json"))
    assert wrong_area == (404, "not_found")
    assert not PriceOverride.objects.filter(makerspace=space).exists()
    assert AuditLog.objects.filter(action="pricing.override_set").count() == audits

    done = client(world["manager"]).put(url, body, format="json")  # home control: the manager of the archived item
    assert done.status_code == 200, done.content
    assert PriceOverride.objects.get(product=product, component="rental_per_day").amount == 4
    assert InventoryProduct.objects.get(pk=product.pk).is_archived is True
    assert AuditLog.objects.filter(action="pricing.override_set").count() == audits + 1
