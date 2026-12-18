"""Turning off enrolment keeps existing buyers, benefits and owned orders."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.payments.models import PriceDiscount
from apps.shop.checkout import Buyer, place_online_order
from apps.shop.models import ShopOrder
from tests.modules.family_helpers import account, family_space
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.shop.helpers import client, line, manager, member, payment_for, product
from tests.shop.helpers import switch as enable

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop]


@pytest.mark.parametrize("membership_on", [False, True])
@pytest.mark.parametrize("shop_on", [False, True])
def test_member_benefits_and_owned_orders_follow_shop(membership_on, shop_on):
    space = family_space("mm2-member-shop", "membership", "member_accounts", "shop")
    enable(space, "charges.enabled", "charges.shop", "charges.discounts", "shop.online", "shop.member_prices")
    seller, buyer = manager(space), member(space)
    _, variant = product(space, seller, name="Members' kit", price="100.00", members_only=True)
    PriceDiscount.objects.create(
        makerspace=space, name="Members", audience="all_members", percent_bps=1000,
        domains=["shop"], created_by=seller,
    )
    basket = {"lines": [line(variant)]}
    order, charge = place_online_order(space, Buyer(buyer, "Member buyer", buyer.email, buyer), basket)
    assert charge.amount == Decimal("90.00")
    if not membership_on:
        switch(space, "membership")
    if not shop_on:
        switch(space, "shop")

    buyer_client = client(buyer)
    outsider_client = client(account("mm2-shop-outsider"))
    quote_url = reverse("public-shop-quote", kwargs={"makerspace_slug": space.slug})
    listing_url = reverse("member-shop-orders")
    detail_url = reverse("member-shop-order", args=[order.pk])
    with no_domain_writes():
        quote = buyer_client.post(quote_url, basket, format="json")
        outsider = outsider_client.post(quote_url, basket, format="json")
        listing = buyer_client.get(listing_url)
        detail = buyer_client.get(detail_url)
    assert listing.status_code == 200
    if shop_on:
        assert quote.status_code == 200, quote.data
        assert Decimal(quote.data["total"]) == Decimal("90.00")
        assert (outsider.status_code, outsider.data["code"]) == (403, "member_only")
        assert [row["id"] for row in listing.data["results"]] == [order.pk]
        assert (detail.status_code, detail.data["id"]) == (200, order.pk)
        orders_url = reverse("public-shop-orders", kwargs={"makerspace_slug": space.slug})
        placed = buyer_client.post(orders_url, {**basket, "quote_digest": quote.data["digest"]}, format="json")
        assert placed.status_code == 201, placed.data
        new_order = ShopOrder.objects.get(pk=placed.data["order"]["id"], makerspace=space, buyer=buyer)
        new_debt = payment_for(new_order)
        assert new_order.pk != order.pk
        assert (new_debt.status, new_debt.provider, new_debt.amount) == ("pending", "unclaimed", Decimal("90.00"))
    else:
        for response in (quote, outsider):
            assert (response.status_code, response.data["code"]) == (404, "module_disabled")
        assert (listing.data["count"], listing.data["results"]) == (0, [])
        assert (detail.status_code, detail.data["code"]) == (404, "not_found")
    order.refresh_from_db()
    assert order.buyer_id == buyer.pk
