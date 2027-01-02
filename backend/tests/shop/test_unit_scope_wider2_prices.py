"""unit-scope-wider-2 F8 (decision 2304): prices and tax rates belong to staff of the whole space.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.shop import services_catalogue, unit_scope
from apps.shop.models import ShopProduct, ShopVariant
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused,
)
from tests.shop.helpers import product
from tests.shop.test_unit_scope_wider2 import shop_world


def test_a_new_price_is_refused_and_the_saved_one_is_not_a_change(limits):
    limits.narrow = {A.MANAGE_SHOP}
    unit_scope.require_price_change(ACTOR, 7, Decimal("5.00"), Decimal("5.0"))
    assert refused(unit_scope.require_price_change, ACTOR, 7, Decimal("5.00"), Decimal("6.00"))
    assert refused(unit_scope.require_price_change, ACTOR, 7, None, 1800)
    limits.narrow = set()
    unit_scope.require_price_change(ACTOR, 7, Decimal("5.00"), Decimal("6.00"))


def test_saving_a_variant_asks_before_its_price_changes(limits, monkeypatch):
    monkeypatch.setattr(services_catalogue.MakerspacePaymentSettings, "for_makerspace",
                        lambda space: NS(default_currency="usd"))
    row = ShopVariant(pk=3, makerspace_id=7, price=Decimal("5.00"))
    monkeypatch.setattr(ShopVariant.objects, "select_for_update", lambda: NS(get=lambda pk: row), raising=False)
    limits.narrow = {A.MANAGE_SHOP}
    for existing in (row, None):
        assert refused(services_catalogue._save_variant, SPACE, ShopProduct(pk=1, makerspace_id=7), {"price": Decimal("6.00")}, ACTOR, existing)
    assert row.price == Decimal("5.00")


@pytest.mark.django_db(transaction=True)
def test_prices_and_tax_stay_while_the_rest_of_a_product_can_change():
    world, limited, boss = shop_world("usw2-price")
    row, variant = product(world.space, world.boss, price="5.00")
    url = f"/api/v1/admin/shop/products/{row.pk}/"
    body = lambda price, **more: {"variants": [{"id": variant.pk, "name": "Standard", "price": price}], **more}  # noqa: E731
    assert forbids(limited.patch(url, body("6.00"), format="json"))
    assert forbids(limited.patch(url, {"tax_rate_bps": 1800}, format="json"))
    assert forbids(limited.patch(url, {"variants": [{"name": "Large", "price": "9.00"}]}, format="json"))
    assert forbids(limited.post(f"/api/v1/admin/makerspaces/{world.space.pk}/shop/products/",
                                {"name": "New", "price": "1.00"}, format="json"))
    variant.refresh_from_db()
    row.refresh_from_db()
    assert variant.price == Decimal("5.00") and row.tax_rate_bps is None and row.variants.count() == 1
    assert limited.patch(url, body("5.00", description="Blue"), format="json").status_code == 200
    restock = limited.post(f"/api/v1/admin/shop/variants/{variant.pk}/stock/", {"kind": "restock", "quantity": 2},
                           format="json")
    assert restock.status_code == 200, restock.content
    assert boss.patch(url, body("6.00", tax_rate_bps=1800), format="json").status_code == 200
    variant.refresh_from_db()
    assert variant.price == Decimal("6.00")
