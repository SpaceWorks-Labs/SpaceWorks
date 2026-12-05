"""Shop retry outcomes include stock holds, debt, audit and addressed outboxes."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import Payment
from apps.shop.models import ShopOrder
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from tests.shop.helpers import line, manager, member, payment_for, product, shop_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_shop, pytest.mark.area_payments_ledger]
CASES = {"apps.shop.views_public.PublicShopOrderView:POST": ("free", "debt")}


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
