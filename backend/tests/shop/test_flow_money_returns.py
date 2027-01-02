"""FLOW-MONEY: a line returned in instalments is refunded to the last penny."""

from decimal import Decimal

import pytest

from apps.shop.models import ShopOrder, ShopOrderLine, ShopOrderReturn

from .helpers import client, line, product, shop_manager, shop_space

pytestmark = pytest.mark.django_db


def _sale(space, seller, variant, qty):
    response = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/",
                                   {"lines": [line(variant, qty)], "method": "cash"}, format="json")
    assert response.status_code == 201, response.content
    return ShopOrder.objects.get(pk=response.json()["id"])


def _return(seller, order, line_id, quantity):
    return client(seller).post(f"/api/v1/admin/shop/orders/{order.pk}/returns/", {"rows": [
        {"line_id": line_id, "quantity": quantity, "disposition": "restock"}]}, format="json")


def test_instalment_returns_refund_the_whole_line_total():
    space = shop_space("flow-ret-a", "shop.returns")
    seller = shop_manager(space)
    _row, variant = product(space, seller, price="10.00", stock=5)
    order = _sale(space, seller, variant, 3)
    row = order.lines.get()
    ShopOrderLine.objects.filter(pk=row.pk).update(line_total=Decimal("10.00"))  # 3 units, 10.00: 3.33 each, rounded down
    assert _return(seller, order, row.pk, 2).status_code == 200
    assert _return(seller, order, row.pk, 1).status_code == 200
    total = sum(r.amount for r in ShopOrderReturn.objects.filter(line=row))
    assert total == Decimal("10.00")


def test_one_call_returning_two_rows_of_one_line_also_balances():
    space = shop_space("flow-ret-b", "shop.returns")
    seller = shop_manager(space)
    _row, variant = product(space, seller, price="10.00", stock=5)
    order = _sale(space, seller, variant, 3)
    row = order.lines.get()
    ShopOrderLine.objects.filter(pk=row.pk).update(line_total=Decimal("10.00"))
    response = client(seller).post(f"/api/v1/admin/shop/orders/{order.pk}/returns/", {"rows": [
        {"line_id": row.pk, "quantity": 1, "disposition": "restock"},
        {"line_id": row.pk, "quantity": 2, "disposition": "restock"}]}, format="json")
    assert response.status_code == 200, response.content
    assert sum(r.amount for r in ShopOrderReturn.objects.filter(line=row)) == Decimal("10.00")
