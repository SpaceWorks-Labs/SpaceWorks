"""Round 24B shard 08 (decisions 627, 760, 996): shop-hold / notify-me stamps.

* ``availability_shop.release_hold``        ``released_at`` of a released checkout hold is the call instant
* ``notify_me.availability_rose``           the first rise latches ``ready_at`` at the call instant
* ``arrival_projection.arrival_data``       ``can_arrive`` = ``starts_at - 30 min <= now <= ends_at`` (both inclusive); ``can_depart`` (staff) from ``starts_at - EARLIEST_BEFORE_START``
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, fill, freeze, key, mk_world, reread, stamps
from tests.census.round11_r8_world_census_D04 import new_user, product_of


def NS_world(world):
    from types import SimpleNamespace as NS
    return NS(world=world.base)


def held(case, end):
    from apps.shop.models import ShopCheckoutHold, ShopOrder, ShopVariant
    world = mk_world(case)
    order = fill(ShopOrder, world.ctx, makerspace=world.space, status="pending", channel="online", currency="usd", pickup_code=uuid4().hex[:12])
    variant = fill(ShopVariant, world.ctx, makerspace=world.space, on_hand=5, held=1)
    hold = fill(ShopCheckoutHold, world.ctx, makerspace=world.space, order=order, variant=variant, quantity=1, expires_at=end + timedelta(hours=1))
    return hold


def watch_world(invoke, case, patch):
    from apps.inventory.models import InventoryProduct, InventoryWatch
    from apps.inventory import notify_me
    end, probes = edges(case)
    patch.setattr(notify_me, "feature_enabled", lambda space, feature, *a, **k: True)
    for at in probes:
        world = mk_world(case)
        product = product_of(NS_world(world))
        InventoryProduct.objects.filter(pk=product.pk).update(available_quantity=3, total_quantity=3, is_public=True, is_archived=False, public_availability_mode="exact_count")
        product.refresh_from_db()
        watch = fill(InventoryWatch, world.ctx, makerspace=world.space, product=product, user=new_user(), ready_at=None, notified_at=None)
        freeze(patch, at)
        invoke(product, 0)
        assert reread("apps.inventory.models.InventoryWatch", "ready_at")(watch) == at, (case.name, at)


def arrival(invoke, case, patch):
    from datetime import timedelta
    from apps.bookings.services_departure import EARLIEST_BEFORE_START
    assert EARLIEST_BEFORE_START == timedelta(minutes=30)  # the length itself: a changed number fails
    from types import SimpleNamespace as NS
    from apps.bookings import arrival_projection
    from apps.bookings.services_departure import EARLIEST_BEFORE_START
    end, probes = edges(case)
    none = NS(objects=NS(filter=lambda **kw: NS(first=lambda: None)))
    patch.setattr(arrival_projection, "MakerspaceMembership", none)
    patch.setattr(arrival_projection, "MakerspaceWaiver", none)
    patch.setattr("apps.makerspaces.platform.feature_enabled", lambda space, feature, *a, **k: False)
    space = NS(makerspace_id=1, name="Census room", is_active=True, makerspace=NS(timezone="America/New_York"))

    def booking(starts, ends):
        return NS(space=space, member_id=1, pk=1, name="Census", status="confirmed", arrived_at=None, departed_at=None, starts_at=starts, ends_at=ends)
    for at, opens, still in zip(probes, (False, True, True), (True, True, False), strict=True):
        freeze(patch, at)
        early = invoke(booking(end + timedelta(minutes=30), end + timedelta(hours=2)))
        assert early["can_arrive"] is opens, (case.name, at, "starts_at - 30 min <= now")
        late = invoke(booking(end - timedelta(hours=2), end))
        assert late["can_arrive"] is still, (case.name, at, "now <= ends_at")
        assert invoke(booking(end + EARLIEST_BEFORE_START, end + timedelta(hours=2)))["can_depart"] is opens, (case.name, at, "can_depart")


_AS, _SS, _SH, _NM = "inventory.availability_stock", "inventory.stock_snapshots", "inventory.availability_shop", "inventory.notify_me"
CASES = {
    key(_SH, "release_hold"): stamps(key(_SH, "release_hold"), held, lambda invoke, row, at: invoke(row.order, "census"),
                                     reread("apps.shop.models.ShopCheckoutHold", "released_at")),
    key(_NM, "availability_rose"): callable_case(key(_NM, "availability_rose"), watch_world),
    key("bookings.arrival_projection", "arrival_data"): callable_case(key("bookings.arrival_projection", "arrival_data"), arrival),
}
DATABASE_CASES = set(CASES) - {key("bookings.arrival_projection", "arrival_data")}
