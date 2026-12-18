from decimal import Decimal

import pytest

from apps.payments.models import MakerspacePaymentSettings
from apps.shop.models import ShopCashSession, ShopOrder, ShopProduct

from .helpers import client, line, product, shop_manager, shop_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("currency, amount, accepted", [
    ("jpy", "100.50", False), ("usd", "1.25", True), ("kwd", "1.250", True), ("kwd", "1.251", True),
])
def test_variant_prices_opening_float_and_cash_count_use_the_currency_exponent(currency, amount, accepted):
    space = shop_space(f"fp-b-shop-{currency}", "shop.cash_up")
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": currency})
    staff = client(shop_manager(space))
    root = f"/api/v1/admin/makerspaces/{space.pk}/shop"
    product = staff.post(f"{root}/products/", {"name": "Kit", "variants": [{"name": "Standard", "price": amount}]},
                         format="json")
    opened = staff.post(f"{root}/cash-sessions/", {"opening_float": amount}, format="json")

    if accepted:
        assert product.status_code == 201, product.data
        assert Decimal(product.data["variants"][0]["price"]) == Decimal(amount)
        assert opened.status_code == 201, opened.data
        assert Decimal(opened.data["opening_float"]) == Decimal(amount)
    else:
        for response, field in ((product, "price"), (opened, "opening_float")):
            assert response.status_code == 400, response.data
            assert response.data["code"] == "invalid_amount_precision"
            assert response.data["field"] == field
        assert not ShopProduct.objects.filter(makerspace=space).exists()
        assert not ShopCashSession.objects.filter(makerspace=space).exists()
        opened = staff.post(f"{root}/cash-sessions/", {"opening_float": "100"}, format="json")
        assert opened.status_code == 201, opened.data

    session_id = opened.data["id"]
    closed = staff.post(f"/api/v1/admin/shop/cash-sessions/{session_id}/close/", {"counted_cash": amount}, format="json")
    if accepted:
        assert closed.status_code == 200, closed.data
        assert Decimal(closed.data["counted_cash"]) == Decimal(amount)
    else:
        assert closed.status_code == 400, closed.data
        assert closed.data["code"] == "invalid_amount_precision"
        assert closed.data["field"] == "counted_cash"
        assert ShopCashSession.objects.get(pk=session_id).status == "open"


def test_cash_sale_cannot_use_a_drawer_in_the_previous_space_currency():
    space = shop_space("fp-b-drawer-currency", "shop.cash_up")
    seller = shop_manager(space)
    staff = client(seller)
    root = f"/api/v1/admin/makerspaces/{space.pk}/shop"
    opened = staff.post(f"{root}/cash-sessions/", {"opening_float": "0"}, format="json")
    assert opened.status_code == 201 and opened.data["currency"] == "usd"
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": "jpy"})
    _, variant = product(space, seller, stock=1)

    sale = staff.post(f"{root}/pos/sale/", {"lines": [line(variant)], "method": "cash"}, format="json")
    assert sale.status_code == 409, sale.data
    assert sale.data["code"] == "cash_session_currency_mismatch"
    assert not ShopOrder.objects.filter(makerspace=space).exists()
    variant.refresh_from_db()
    assert variant.on_hand == 1
