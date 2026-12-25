"""persona-fx-shop-funds, on PostgreSQL: a count that waits for its second person blocks no cash sale."""
from decimal import Decimal

import pytest

from .helpers import client, line, product, shop_manager, shop_space

pytestmark = pytest.mark.django_db


def test_cash_is_sold_beside_a_waiting_drawer_and_only_the_other_person_may_confirm():
    space = shop_space("pos-waiting", "shop.cash_up", "billing.maker_checker")
    ann, ben = shop_manager(space), shop_manager(space, slug="pos-waiting-b")
    _row, variant = product(space, ann, price="250.00")
    listing = f"/api/v1/admin/makerspaces/{space.pk}/shop/cash-sessions/"
    first = client(ann).post(listing, {"opening_float": "0"}, format="json").json()
    url = f"/api/v1/admin/shop/cash-sessions/{first['id']}/"
    assert client(ann).post(url + "close/", {"counted_cash": "0"}, format="json").json()["status"] == "closing"
    second = client(ben).post(listing, {"opening_float": "0"}, format="json")
    assert second.status_code == 201, second.content
    sale = client(ben).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/",
                            {"lines": [line(variant)], "method": "cash"}, format="json")
    assert sale.status_code == 201, sale.content
    rows = {row["id"]: row for row in client(ben).get(listing).json()["results"]}
    assert Decimal(rows[second.json()["id"]]["expected_now"]) == Decimal("250")
    assert rows[first["id"]]["may_confirm"] is True
    mine = {row["id"]: row for row in client(ann).get(listing).json()["results"]}
    assert mine[first["id"]]["may_confirm"] is False
