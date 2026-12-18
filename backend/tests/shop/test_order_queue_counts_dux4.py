"""DEEP-UX-4: the staff order queue reports per-status counts and finds orders by buyer or number."""

import pytest

from apps.shop.models import ShopOrder

from .helpers import client, line, member, product, shop_manager, shop_space

pytestmark = pytest.mark.django_db


def sale(space, seller, variant, buyer=None):
    body = {"lines": [line(variant, 1)], "method": "cash"}
    if buyer:
        body["member_id"] = buyer.pk
    response = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/", body, format="json")
    assert response.status_code == 201, response.content
    return ShopOrder.objects.get(pk=response.json()["id"])


def orders(seller, space, **params):
    response = client(seller).get(f"/api/v1/admin/makerspaces/{space.pk}/shop/orders/", params)
    assert response.status_code == 200, response.content
    return response.json()


def test_status_counts_ignore_the_status_filter_and_cover_every_status():
    space = shop_space("queue-counts")
    seller = shop_manager(space)
    _product, variant = product(space, seller, price="10.00", stock=10)
    first = sale(space, seller, variant)
    sale(space, seller, variant)
    ShopOrder.objects.filter(pk=first.pk).update(status=ShopOrder.Status.READY)

    body = orders(seller, space, status="ready")
    assert [row["id"] for row in body["results"]] == [first.pk]
    assert body["count"] == 1
    counts = body["status_counts"]
    assert set(counts) == set(ShopOrder.Status.values)
    assert counts["ready"] == 1
    assert sum(counts.values()) == 2


def test_q_finds_by_order_number_and_buyer_name_and_counts_follow_it():
    space = shop_space("queue-search")
    seller = shop_manager(space)
    buyer = member(space, "zebrabuyer")
    _product, variant = product(space, seller, price="10.00", stock=10)
    mine = sale(space, seller, variant, buyer)
    other = sale(space, seller, variant)

    by_name = orders(seller, space, q="zebrab")
    assert [row["id"] for row in by_name["results"]] == [mine.pk]
    assert sum(by_name["status_counts"].values()) == 1
    by_number = orders(seller, space, q=f"#{other.pk}")
    assert [row["id"] for row in by_number["results"]] == [other.pk]


def test_foreign_space_queue_is_refused():
    space = shop_space("queue-own")
    foreign = shop_space("queue-foreign")
    seller = shop_manager(space)
    response = client(seller).get(f"/api/v1/admin/makerspaces/{foreign.pk}/shop/orders/")
    assert response.status_code in (403, 404)
