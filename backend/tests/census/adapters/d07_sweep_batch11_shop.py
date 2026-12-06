"""Shop controls with a real cash close, order lifecycle and catalogue rows."""
from decimal import Decimal
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch06_events import member, new_event


CONFIRM = ("admin-shop-cash-session-confirm", "POST")
CASH_LIST = ("admin-shop-cash-sessions", "GET")
OFFER = ("admin-shop-event-offer", "PUT")
LOOKUP = ("admin-shop-member-lookup", "GET")
COLLECT = ("admin-shop-order-collect", "POST")
CASES = {CONFIRM, CASH_LIST, OFFER, LOOKUP, COLLECT}


def cash_command(case, world):
    # 1290 sweep: leave a close proposed by an independent seller for real second-person confirmation; backend/apps/shop/services_cash.py:34-46,80-115
    from apps.shop.services_cash import close_cash, open_cash
    from tests.shop.helpers import shop_manager, switch

    actor = world.actor
    if case == CONFIRM:
        # Use a fresh instance because this feature change is rolled back with the route fixture.
        space = switch(type(world.space).objects.get(pk=world.space.pk), "billing.maker_checker")
        actor = shop_manager(space, slug=f"d07-checker-{uuid4().hex[:8]}")
    else:
        space = world.space
    row = open_cash(space, actor=actor, opening_float=Decimal("12.00"))
    if case == CONFIRM:
        row = close_cash(row, actor=actor, counted_cash=Decimal("12.00"))
        assert row.status == "closing"
        return {"pk": row.pk}, None, None, row
    return {}, None, None, row


def collect_command(world):
    # 1290 sweep: place a real paid pickup order and use its own pickup code; backend/apps/shop/checkout.py:151-199 and services_orders.py:96-114
    from apps.shop.checkout import Buyer, place_online_order
    from apps.shop.services_orders import mark_ready
    from tests.shop.helpers import line, product

    person = member(world, "shop-pickup")
    _, variant = product(world.space, world.actor, name="D07 free shop pickup", price="0.00", is_public=True)
    buyer = Buyer(account=person, name=person.display_name, email=person.email, actor=person)
    order, payment = place_online_order(world.space, buyer, {"lines": [line(variant)]})
    order.refresh_from_db()
    assert payment is None and order.status == "paid"
    order = mark_ready(order, actor=world.actor)
    return {"pk": order.pk}, {"pickup_code": order.pickup_code}, None, order


def command(case, world):
    if case in {CONFIRM, CASH_LIST}:
        return cash_command(case, world)
    if case == COLLECT:
        return collect_command(world)
    if case == LOOKUP:
        # 1290 sweep: search for the actual active community account used as the result witness; backend/apps/shop/views_staff_pos.py:92-103
        person = member(world, "shop-search")
        return {}, None, {"q": person.username}, person
    # 1290 sweep: offer an active shop variant on a published event visible to Shop Managers; backend/apps/shop/event_offers.py:31-45,60-88
    from tests.shop.helpers import product

    event = new_event(world, publish=True)
    _, variant = product(world.space, world.actor, name="D07 event merchandise")
    return {"event_id": event.pk}, {"variant_ids": [variant.pk]}, None, variant


def assert_control(case, response, witness, actor):
    # 1290 sweep: assert the precise checker, order, variant and member the staff route operated on; backend/apps/shop/views_staff_pos.py:92-116,152-154 and views_staff_orders.py:128-133
    data = response.data
    if case == CONFIRM:
        assert (data["id"], data["status"], data["closed_by"], data["confirmed_by"]) == (
            witness.pk, "closed", witness.closed_by_id, actor.pk)
    elif case == CASH_LIST:
        assert (witness.pk, "open", witness.opened_by_id) in {
            (row["id"], row["status"], row["opened_by"]) for row in data["results"]}
    elif case == COLLECT:
        assert (data["id"], data["status"]) == (witness.pk, "collected")
    elif case == LOOKUP:
        assert data == [{"id": witness.pk, "name": witness.get_full_name() or witness.display_name or witness.username}]
    else:
        assert data["variant_ids"] == [witness.pk]
