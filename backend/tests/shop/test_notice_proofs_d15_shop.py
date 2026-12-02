"""D15 notice proofs for the shop: low stock, an unfillable paid order, a moved event pickup.

Each test drives the real writer (stock movement, settlement, the desk's move-pickup route) and asserts the
persisted rows: exact recipient set, exact count, and that a replayed or refused transition adds none.
"""
import pytest
from django.test import TestCase
from django.utils import timezone

from apps.integrations.models import NotificationDeliveryLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.models import Payment
from apps.shop.models import ShopCheckoutHold, ShopOrder, ShopVariant
from apps.shop.services_catalogue import move_stock
from apps.shop.settlement import settle_paid_order
from apps.events.services_lifecycle import cancel

from .helpers import client, manager, member, payment_for, product, shop_manager, shop_space, switch
from .test_hold_return_refund_coordination import _place
from .test_move_event_pickup import _event_order

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _staff_rows(space, event, source_id):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event, audience="staff",
                                               source_id=str(source_id))


def test_shop_low_stock_reaches_exactly_the_shop_authority_once_and_not_above_the_reorder_point():
    space = shop_space("d15-low", "shop.reorder")
    switch(space, "inventory.tobuy", on=False)  # without a To-Buy desk the staff are told instead
    seller, boss = shop_manager(space), manager(space)
    _row, variant = product(space, seller, stock=5)
    ShopVariant.objects.filter(pk=variant.pk).update(reorder_point=3)
    variant.refresh_from_db()
    with TestCase.captureOnCommitCallbacks(execute=True):
        move_stock(variant, actor=seller, kind="count", quantity=-1, reason="still above")  # 4 > 3: silent
    assert not NotificationEnvelope.objects.filter(makerspace=space, event="shop_low_stock").exists()
    with TestCase.captureOnCommitCallbacks(execute=True):
        move_stock(variant, actor=seller, kind="count", quantity=-1, reason="crossed")  # 3 == reorder point
    rows = _staff_rows(space, "shop_low_stock", variant.pk)
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {seller.pk, boss.pk}
    assert set(rows.values_list("source_kind", flat=True)) == {"shop.stock"}
    with TestCase.captureOnCommitCallbacks(execute=True):
        move_stock(variant, actor=seller, kind="damage", quantity=-1, reason="replayed crossing")
    assert _staff_rows(space, "shop_low_stock", variant.pk).count() == 2  # same dedup key: no second envelope


def _unfillable_order(space, seller, buyer_name):
    _row, variant = product(space, seller, stock=3)
    order = _place(space, member(space, buyer_name), variant, 1)
    Payment.objects.filter(pk=payment_for(order).pk).update(status="paid_online", provider="stripe",
                                                            stripe_payment_intent_id=f"pi_{order.pk}")
    # the shelf is emptied behind the hold (a linked consumable used up in the workshop)
    ShopVariant.objects.filter(pk=variant.pk).update(on_hand=0, held=0)
    ShopCheckoutHold.objects.filter(order=order).update(released_at=timezone.now(),
                                                        release_reason=ShopCheckoutHold.Reason.CANCELLED)
    return order


@pytest.mark.django_db(transaction=True)
def test_shop_order_unfulfilled_tells_shop_staff_once_and_a_filled_or_replayed_order_adds_none():
    space = shop_space("d15-unfilled", "shop.online", "shop.holds")
    seller, boss = shop_manager(space), manager(space)
    order = _unfillable_order(space, seller, "unlucky")
    settle_paid_order(order.pk)
    order.refresh_from_db()
    assert order.status == "unfulfilled"
    rows = _staff_rows(space, "shop_order_unfulfilled", order.pk)
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {seller.pk, boss.pk}
    assert set(rows.values_list("source_kind", flat=True)) == {"shop.order"}
    settle_paid_order(order.pk)  # a replayed webhook or the sweep: the order is no longer open
    assert _staff_rows(space, "shop_order_unfulfilled", order.pk).count() == 2
    _row, stocked = product(space, seller, name="Stocked", sku="d15-ok", stock=3)
    filled = _place(space, member(space, "lucky"), stocked, 1)
    Payment.objects.filter(pk=payment_for(filled).pk).update(status="paid_online", provider="stripe",
                                                             stripe_payment_intent_id=f"pi_{filled.pk}")
    settle_paid_order(filled.pk)
    assert ShopOrder.objects.get(pk=filled.pk).status == "paid"
    assert not _staff_rows(space, "shop_order_unfulfilled", filled.pk).exists()


def test_shop_order_pickup_moved_queues_one_webhook_and_a_refused_or_replayed_move_queues_none(monkeypatch):
    from apps.integrations import notification_catalog

    monkeypatch.setattr(notification_catalog, "is_notification_enabled", lambda *args: True)
    space, actor, _buyer, event, _variant, order, path = _event_order("d15-moved")
    seller = shop_manager(space)
    log = NotificationDeliveryLog.objects.filter(makerspace=space, event="shop_order_pickup_moved")
    assert client(seller).post(path).status_code == 409  # the event is still on: refused
    assert log.count() == 0
    cancel(event, actor=actor, notify=False)
    assert client(seller).post(path).status_code == 200
    assert log.count() == 1
    row = log.get()
    assert (row.channel, row.feature) == ("webhook", "payments")
    assert row.payload["shop_order_id"] == order.pk
    assert client(seller).post(path).status_code == 200  # replay is a no-op
    assert log.count() == 1
