"""Shop lifecycle and public-image subjects for the role matrix."""
from decimal import Decimal

from tests.census.adapters.d07_sweep_batch06_events import member, new_event


MOVE = ("admin-shop-order-move-pickup-to-space", "POST")
READY = ("admin-shop-order-ready", "POST")
RETURN = ("admin-shop-order-returns", "POST")
PAY = ("admin-shop-order-take-payment", "POST")
QUOTE = ("admin-shop-pos-quote", "POST")
SALE = ("admin-shop-pos-sale", "POST")
IMAGES = {("admin-shop-product-image", method) for method in ("POST", "PUT")}
ORDERS = {MOVE, READY, RETURN, PAY}
CASES = ORDERS | {QUOTE, SALE} | IMAGES


def order_command(case, world):
    # 1290 sweep: place the order with a real buyer, charge or interrupted event pickup; backend/apps/shop/checkout.py:73-84,171-202 and services_orders.py:62-84
    from apps.events.services_lifecycle import cancel
    from apps.shop.checkout import Buyer, place_online_order
    from apps.shop.pickup_status import pickup_requires_staff_confirmation
    from tests.shop.helpers import line, product, switch

    space = type(world.space).objects.get(pk=world.space.pk)
    switch(space, "shop.online", "charges.enabled", "charges.shop")
    if case == PAY:
        switch(space, "payments.shop", on=False)
    elif case == MOVE:
        switch(space, "shop.event_pickup")
    person = member(world, "shop-order")
    _, variant = product(space, world.actor, price="100.00" if case == PAY else "0.00", is_public=True)
    buyer = Buyer(account=person, name=person.display_name, email=person.email, actor=person)
    values = {"lines": [line(variant)]}
    if case == MOVE:
        event = new_event(world, publish=True)
        values.update(pickup_at="event", pickup_event_id=event.pk)
    order, payment = place_online_order(space, buyer, values)
    order.refresh_from_db()
    body = None
    if case == MOVE:
        cancel(event, actor=world.actor, notify=False)
        order.refresh_from_db()
        assert pickup_requires_staff_confirmation(order)
    if case == PAY:
        assert (order.status, payment.status) == ("awaiting_payment", "pending")
        body = {"method": "upi", "reference": "D07 desk receipt", "hand_over": True}
    else:
        assert (order.status, payment) == ("paid", None)
    if case == RETURN:
        body = {"rows": [{"line_id": order.lines.get().pk, "quantity": 1, "disposition": "restock"}]}
    return {"pk": order.pk}, body, None, order


def command(case, world, objects):
    # 1290 sweep: address an active in-stock variant or its real tenant-prefixed staging key; backend/apps/shop/pricing.py:60-72 and views_staff_images.py:50-93
    from tests.census.adapters.d07_state_builders import png_bytes
    from tests.census.adapters.d07_sweep_batch06_media import stage_cover
    from tests.shop.helpers import line, product, switch

    if case in ORDERS:
        return order_command(case, world)
    space = type(world.space).objects.get(pk=world.space.pk)
    if case in {QUOTE, SALE}:
        switch(space, "charges.enabled", "charges.shop")
    item, variant = product(space, world.actor)
    if case in IMAGES:
        body = (stage_cover(item, "shop", objects) if case[1] == "PUT" else
                {"content_type": "image/png", "filename": "d07-shop.png", "size": len(png_bytes())})
        return {"pk": item.pk}, body, None, item
    body = {"lines": [line(variant)]}
    if case == SALE:
        body.update(method="upi", reference="D07 POS receipt")
    return {}, body, None, variant


def assert_control(case, prepared, response, witness):
    # 1290 sweep: prove the specific order transition, line, settlement or staged image; backend/apps/shop/views_staff_orders.py:96-163, views_staff_images.py:50-96 and services_pos.py:102-151
    from apps.inventory import public_image_storage

    data = response.data
    if case in ORDERS:
        assert data["id"] == witness.pk
        if case == MOVE:
            assert (data["status"], data["pickup_at"], data["pickup_event"],
                    data["pickup_requires_staff_confirmation"]) == ("paid", "space", None, False)
        elif case == READY:
            assert data["status"] == "ready" and data["ready_at"]
        elif case == RETURN:
            assert data["status"] == "refunded"
            row, = data["returns"]
            assert (row["line_id"], row["quantity"], row["disposition"]) == (
                witness.lines.get().pk, 1, "restock")
        else:
            assert (data["status"], data["payment_status"]) == ("collected", "paid_offline")
    elif case in IMAGES:
        if case[1] == "POST":
            key = data["object_key"]
            assert key.startswith(f"shop/{witness.makerspace_id}/") and key.endswith(".png")
            from tests.census.adapters.d07_sweep_batch06_media import staging_locator

            _, staged = staging_locator(key)
            assert data.get("fields", {}).get("key") == staged or data["url"].endswith("/" + staged)
        else:
            assert (data["id"], data["image_url"]) == (
                witness.pk, public_image_storage.public_url(prepared.body["object_key"]))
    else:
        assert [(row["variant_id"], Decimal(row["quantity"])) for row in data["lines"]] == [
            (witness.pk, Decimal(1))]
        if case == SALE:
            assert (data["channel"], data["status"], data["payment_status"]) == ("pos", "collected", "paid_offline")
            assert data["collected_at"]
        else:
            assert len(data["digest"]) == 64 and Decimal(data["amount_due"]) > 0
