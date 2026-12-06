"""Round 38 shard 02 (decision 1137, FLOW-MONEY): the returns window a bundle order keeps its kit's shape frozen for.

``shop.bundle_guard.require_bundle_shape_free`` refuses a change to a kit's parts / bundle mode while a bundle order that took them
can still move stock. A COLLECTED order stays in scope for exactly the span ``shop.services_returns.record_return`` still accepts a
return: that function refuses when ``now > paid_at + returns_window_days``, so the order is returnable AT ``paid_at + window`` and gone
one microsecond later. Decision, taken deliberately to match that boundary: the deadline is INCLUSIVE of the instant (the kit is still
locked AT ``paid_at + window``, free at ``+ 1us``); the unit is an elapsed ``timedelta`` of days, never a local calendar day, because
``returns_window_days`` is counted from the payment instant (decision 627 governs calendar days, which this is not).

The proof runs the REAL function against a REAL bundle order (seeded directly (an HTTP sale would hold the census gate lock)), with the clock frozen at the boundary.
"""
from datetime import timedelta

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key


def bundle_window(invoke, case, patch):
    from django.utils import timezone
    from apps.shop.errors import ShopRefused
    from apps.shop.models import ShopOrder, ShopOrderLine, ShopSettings
    from apps.shop.services_catalogue import move_stock, save_product
    from tests.shop.helpers import product, shop_manager, shop_space

    space = shop_space("census-bundle-" + "".join(c if c.isalnum() else "-" for c in case.name.lower())[:30], "shop.bundles", "shop.returns")
    seller = shop_manager(space)
    _row, part = product(space, seller, name="Board", stock=10)
    kit = save_product(space, {"kind": "kit", "name": "Starter", "bundle_mode": True, "price": 20,
                               "components": [{"variant_id": part.pk, "quantity": 2}]}, actor=seller)
    move_stock(kit.variants.get(), actor=seller, kind="restock", quantity=3, reason="seed")
    # The order is written directly: an HTTP sale here would run inside the census gate transaction, which holds the
    # source-gate advisory lock the census refuses to dispatch under. The guard reads only status, paid_at, the
    # frozen ``bundles`` flag and the line's variant, so those are exactly what is seeded.
    paid = timezone.now()
    order = ShopOrder.objects.create(makerspace=space, created_by=seller, status="collected", paid_at=paid, collected_at=paid,
                                     pickup_code="CENSUS", currency="inr", total="20", subtotal="20", amount_due="20",
                                     pricing_snapshot={"bundles": True})
    ShopOrderLine.objects.create(order=order, variant=kit.variants.get(), label="Starter", quantity=1, unit_amount=20, line_total=20)
    edge = paid + timedelta(days=ShopSettings.for_makerspace(space).returns_window_days)
    kit.refresh_from_db()

    def attempt(at):
        freeze(patch, at)
        try:
            invoke(space, kit, {"bundle_mode": False}, None)
            return "free"
        except ShopRefused as caught:
            return caught.detail["code"]

    assert attempt(edge - EDGE) == "bundle_in_use", (case.name, "still returnable one microsecond before the window ends")
    assert attempt(edge) == "bundle_in_use", (case.name, "returnable AT paid_at + window (inclusive, as record_return)")
    assert attempt(edge + EDGE) == "free", (case.name, "closed one microsecond after the window")


CASES = {key("shop.bundle_guard", "require_bundle_shape_free"): callable_case(key("shop.bundle_guard", "require_bundle_shape_free"), bundle_window)}
DATABASE_CASES = set(CASES)
