"""Shop orders use the core ledger with or without online checkout."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from django.urls import reverse

from apps.payments.models import Payment
from apps.shop import services_pos
from apps.shop.models import ShopOrder
from apps.shop.services_pos import collect_payment
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.payments.test_models import configured_settings
from tests.shop.helpers import client, line, manager, member, payment_for, product, shop_space
from tests.shop.helpers import switch as enable

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop, pytest.mark.area_payments_ledger]


def order_url(space):
    return reverse("public-shop-orders", kwargs={"makerspace_slug": space.slug})


def post_order(space, buyer, variant):
    return client(buyer).post(order_url(space), {"lines": [line(variant)]}, format="json")


@pytest.fixture
def stripe_checkout(monkeypatch):
    calls = []

    def create(*args, **kwargs):
        calls.append((args, kwargs))
        return {"id": "cs_mm2_shop", "url": "https://checkout.stripe.test/cs_mm2_shop"}

    monkeypatch.setattr("apps.payments.services_checkout.stripe_client.create_checkout_session", create)
    monkeypatch.setattr(
        "apps.payments.services_checkout.member_payment_return_url", lambda space: "https://space.example/member",
    )
    return calls


@pytest.mark.parametrize("shop_on", [False, True])
@pytest.mark.parametrize("rail_on", [False, True])
def test_online_shop_order_uses_ledger_and_only_uses_configured_rail_when_on(shop_on, rail_on, stripe_checkout):
    space = shop_space("mm2-shop-rail", "shop.online", "shop.holds", "payments.enabled", "payments.shop")
    seller, buyer = manager(space), member(space)
    _, variant = product(space, seller, price="25.00", stock=4)
    configured_settings(space)
    if rail_on:
        enable(space, modules=("payments",))
    else:
        switch(space, "payments")
    if not shop_on:
        switch(space, "shop")
        with no_domain_writes():
            response = post_order(space, buyer, variant)
        assert (response.status_code, response.data["code"]) == (404, "module_disabled")
        assert not ShopOrder.objects.filter(makerspace=space).exists()
        assert not Payment.objects.filter(makerspace=space).exists()
        assert stripe_checkout == []
        return

    response = post_order(space, buyer, variant)
    assert response.status_code == 201, response.data
    order = ShopOrder.objects.get(pk=response.data["order"]["id"])
    charge = payment_for(order)
    assert (charge.amount, charge.status, charge.member_id) == (Decimal("25.00"), Payment.Status.PENDING, buyer.pk)
    assert Payment.objects.filter(makerspace=space, subject_type="shop_order", subject_id=order.pk).count() == 1
    assert order.holds.get().quantity == 1
    if rail_on:
        assert order.status == ShopOrder.Status.HELD
        assert (charge.provider, charge.online_rail, charge.stripe_checkout_session_id) == (
            Payment.Provider.STRIPE, Payment.OnlineRail.CHECKOUT, "cs_mm2_shop",
        )
        assert response.data["checkout_url"] == "https://checkout.stripe.test/cs_mm2_shop"
        assert len(stripe_checkout) == 1
    else:
        assert order.status == ShopOrder.Status.AWAITING_PAYMENT
        assert (charge.provider, charge.online_rail, response.data["checkout_url"]) == ("unclaimed", None, "")
        assert stripe_checkout == []


def test_shop_debt_can_be_paid_at_the_desk_or_claimed_by_the_first_checkout(stripe_checkout, monkeypatch):
    space = shop_space("mm2-retained-shop-debt", "shop.online", "shop.holds")
    switch(space, "payments")
    switch(space, "shop.cash_up")
    seller, online_buyer, desk_buyer = manager(space), member(space, "online"), member(space, "desk")
    _, variant = product(space, seller, price="25.00", stock=4)
    configured_settings(space)
    charges = []
    for buyer in (online_buyer, desk_buyer):
        response = post_order(space, buyer, variant)
        assert response.status_code == 201, response.data
        order = ShopOrder.objects.get(pk=response.data["order"]["id"])
        charge = payment_for(order)
        assert (charge.provider, charge.status) == (Payment.Provider.UNCLAIMED, Payment.Status.PENDING)
        charges.append((order, charge))
    (_, online), (desk_order, desk) = charges

    received = datetime(2025, 2, 4, 12, tzinfo=timezone.utc)
    settlement = {"method": "cash", "reference": "MM2-DESK-RECEIPT", "received_at": received}
    settle = services_pos._settle

    def fail_after_receipt(*args, **kwargs):
        settle(*args, **kwargs)
        assert desk.manual_settlements.count() == 1
        desk_order.refresh_from_db()
        variant.refresh_from_db()
        assert (desk_order.status, variant.on_hand) == ("collected", 3)
        raise RuntimeError("shop settlement interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(services_pos, "_settle", fail_after_receipt)
        with pytest.raises(RuntimeError, match="shop settlement interrupted"):
            collect_payment(desk_order, actor=seller, **settlement)
    desk.refresh_from_db()
    desk_order.refresh_from_db()
    variant.refresh_from_db()
    assert (desk.status, desk_order.status, variant.on_hand) == ("pending", "awaiting_payment", 4)
    assert not desk.manual_settlements.exists()

    collect_payment(desk_order, actor=seller, **settlement)
    desk.refresh_from_db()
    desk_order.refresh_from_db()
    receipt = desk.manual_settlements.get()
    assert (desk.status, desk.provider, desk_order.status) == ("paid_offline", "unclaimed", "collected")
    assert (receipt.method, receipt.reference, receipt.received_at, receipt.amount, receipt.recorded_by_id) == (
        "cash", "MM2-DESK-RECEIPT", received, Decimal("25.00"), seller.pk,
    )

    enable(space, "payments.enabled", "payments.shop", modules=("payments",))
    checkout = f"/api/v1/member/makerspaces/{space.pk}/payments/{online.pk}/checkout"
    for _ in range(2):
        response = client(online_buyer).post(checkout)
        assert response.status_code == 200, response.data
        assert response.data["checkout_url"] == "https://checkout.stripe.test/cs_mm2_shop"
    assert len(stripe_checkout) == 1
    with pytest.raises(DatabaseError, match="payment provider is immutable once claimed"), transaction.atomic():
        Payment.objects.filter(pk=online.pk).update(provider=Payment.Provider.RAZORPAY)
    online.refresh_from_db()
    assert (online.provider, online.stripe_checkout_session_id, online.status) == (
        Payment.Provider.STRIPE, "cs_mm2_shop", Payment.Status.PENDING,
    )
    assert not online.manual_settlements.exists()
