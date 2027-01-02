"""Shop retry outcomes include stock holds, debt, audit and addressed outboxes."""
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.payments.models import Payment, Refund, RefundCase
from apps.shop.models import ShopOrder
from apps.shop.services_pos import pos_sale
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.shop.helpers import line, manager, member, payment_for, product, shop_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_shop, pytest.mark.area_payments_ledger]
CASES = {
    "apps.shop.views_public.PublicShopOrderView:POST": ("free", "debt"),
    "apps.shop.views_staff_catalogue.ShopVariantStockView:POST": ("restock",),
    "apps.shop.views_staff_orders.ShopOrderReturnView:POST": ("restock",),
}


# Built per test on committed rows: a module-long transaction keeps its source-gate advisory locks until the
# module ends, and the census dispatch guard (conftest.py) refuses every request made under them.
@pytest.fixture
def shop_world():
    with seed_context(transactional=True):
        space = shop_space("census-d02-shop", "shop.online", "shop.holds")
        actor, buyer = manager(space), member(space)
        variants = {kind: product(space, actor, name=kind, price=price, stock=10)[1]
                    for kind, price in (("free", "0.00"), ("debt", "2.50"))}
        yield space, buyer, variants


def observed(request):
    """Round 6 (d02r6-c2): the native changed-intent call flushed the per-call
    ChannelUsageDay buffer the first call had left pending. Count every call
    exactly as the shared factory does (d02_telemetry, decisions 573/576)."""
    from tests.census.adapters.d02_telemetry import for_request
    world = request.prepared.world
    request.telemetry = for_request(world, request.prepared.url, world.native_grant)
    return request


@pytest.mark.parametrize("kind", ["free", "debt"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_order_retry_preserves_the_first_response_and_every_effect(shop_world, kind, transport):
    space, buyer, variants = shop_world
    variant = variants[kind]
    url = f"/api/v1/public/m/{space.slug}/shop/orders/"
    request = observed(prepare_replay(world_for(space, buyer, variant=variant), url,
                                      transport=transport, values={"lines": [line(variant, 2)]}))
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    before_payments, before_orders = Payment.objects.count(), ShopOrder.objects.count()
    audits = AuditLog.objects.filter(action="shop.order_placed").count()
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    order = ShopOrder.objects.get(pk=first.data["order"]["id"])
    assert ShopOrder.objects.count() == before_orders + 1
    assert ShopOrder.objects.filter(makerspace=space, idempotency_key=key).count() == 1
    assert AuditLog.objects.filter(action="shop.order_placed").count() == audits + 1
    assert order.total == (Decimal("0.00") if kind == "free" else Decimal("5.00"))
    assert Payment.objects.count() == before_payments + int(kind == "debt")
    if kind == "debt":
        payment = payment_for(order)
        assert (payment.amount, payment.currency, payment.provider, payment.status) == (
            Decimal("5.00"), order.currency, "unclaimed", "pending")
        assert list(order.holds.values_list("quantity", flat=True)) == [2]
    before = request.effects()
    second = request.send()
    assert second.status_code == 201, second.data
    assert second.data == first.data
    unchanged(before)


@pytest.mark.parametrize("changed", [
    "quantity", "pickup",
])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_reused_order_key_refuses_changed_intent_without_writes(shop_world, changed, transport):
    space, buyer, variants = shop_world
    url = f"/api/v1/public/m/{space.slug}/shop/orders/"
    body = {"lines": [line(variants["debt"], 1)], "pickup_at": "space"}
    request = observed(prepare_replay(world_for(space, buyer, variant=variants["debt"]), url,
                                      transport=transport, values=body))
    changes = {("lines", 0, "quantity"): 2} if changed == "quantity" else {
        "pickup_at": "event", "pickup_event_id": 999999999}
    different = request.changed(changes)
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    before = request.effects()
    response = different.send()
    with replay_assertion():
        assert (response.status_code, response.data.get("code")) == (409, "idempotency_key_reused")
        unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_stock_restock_replays_one_movement_and_refuses_changed_quantity(transport):
    with seed_context(transactional=True):
        space = shop_space("d02-stock-replay")
        actor = manager(space)
        _, variant = product(space, actor, stock=0)
    path = reverse("admin-shop-variant-stock", args=[variant.pk])
    request = observed(prepare_replay(world_for(space, actor, variant=variant), path, transport=transport,
                                      values={"kind": "restock", "quantity": 2, "reason": "Delivery received"}))
    different = request.changed({"quantity": 3})
    assert different.headers == request.headers
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="shop.stock_restocked",
                                     target_id=str(variant.pk))
    assert variant.movements.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (200, None), first.data
    assert (first.data["id"], first.data["on_hand"], first.data["held"], first.data["available"]) == (
        variant.pk, 2, 0, 2,
    )
    movement = variant.movements.get()
    assert (movement.kind, movement.quantity, movement.balance_after, movement.reason, movement.actor_id) == (
        "restock", 2, 2, "Delivery received", actor.pk,
    )
    receipt = audits.get()
    from django.utils.crypto import salted_hmac

    scope = f"{variant._meta.label_lower}:{variant.pk}"
    assert receipt.meta["retry_key"] == salted_hmac(f"shop-retry-key:{scope}", key, algorithm="sha256").hexdigest()
    assert receipt.meta["on_hand"] == 2

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    assert "Idempotency-Replayed" not in first.headers and replay.headers["Idempotency-Replayed"]
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert variant.movements.get().pk == movement.pk and audits.get().pk == receipt.pk
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_shop_return_replays_one_refund_case_and_refuses_changed_disposition(transport):
    with seed_context(transactional=True):
        space = shop_space("d02-return-replay", "shop.returns")
        actor = manager(space)
        _, variant = product(space, actor, price="40.00", stock=3)
        order = pos_sale(space, actor=actor, lines=[line(variant, 2)], method="cash")
    payment = payment_for(order)
    order_line = order.lines.get()
    path = reverse("admin-shop-order-returns", args=[order.pk])
    request = observed(prepare_replay(world_for(space, actor, order=order), path, transport=transport, values={
        "rows": [{"line_id": order_line.pk, "quantity": 1, "disposition": "restock"}],
        "reason": "Unopened",
    }))
    different = request.changed({("rows", 0, "disposition"): "write_off"})
    assert different.headers == request.headers
    returns = order.returns.all()
    movements = variant.movements.filter(kind="returned", order=order)
    cases = RefundCase.objects.filter(payment=payment)
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="shop.refund_requested",
                                     target_id=str(order.pk))
    assert returns.count() == movements.count() == cases.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (200, None), first.data
    returned, movement, case, receipt = returns.get(), movements.get(), cases.get(), audits.get()
    assert (returned.line_id, returned.quantity, returned.disposition, returned.amount, returned.refund_case_id) == (
        order_line.pk, 1, "restock", Decimal("40.00"), case.pk,
    )
    assert (movement.quantity, movement.balance_after) == (1, 2)
    assert (case.due_amount, case.status) == (Decimal("40.00"), "open")
    assert (first.data["id"], [row["id"] for row in first.data["returns"]]) == (order.pk, [returned.pk])
    assert (receipt.meta["case_id"], receipt.meta["return_ids"]) == (case.pk, [returned.pk])
    assert not Refund.objects.filter(payment=payment).exists()

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert (returns.get().pk, movements.get().pk, cases.get().pk, audits.get().pk) == (
        returned.pk, movement.pk, case.pk, receipt.pk,
    )
    assert not Refund.objects.filter(payment=payment).exists()
    unchanged(before)
