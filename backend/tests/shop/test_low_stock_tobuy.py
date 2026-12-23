"""L22 low stock (Q-S13): a To-Buy draft with inventory.tobuy, else a staff notice; bought restocks."""

from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.test import TestCase
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import Makerspace
from apps.procurement.models import ToBuyItem
from apps.shop import notices
from apps.shop.reorder import stock_fell
from apps.shop.services_catalogue import move_stock

from .helpers import manager, product, shop_manager, shop_space, switch

pytestmark = pytest.mark.django_db


def test_crossing_the_reorder_point_raises_one_draft():
    space = shop_space("low-a", "shop.reorder", "inventory.tobuy")
    sm = manager(space)
    _row, variant = product(space, sm, stock=5)
    variant.reorder_point = 3
    variant.save(update_fields=["reorder_point"])
    with TestCase.captureOnCommitCallbacks(execute=True):
        move_stock(variant, actor=sm, kind="count", quantity=-2, reason="counted")
    with TestCase.captureOnCommitCallbacks(execute=True):
        move_stock(variant, actor=sm, kind="damage", quantity=-1, reason="broken")
    drafts = ToBuyItem.objects.filter(source_shop_variant=variant)
    assert drafts.count() == 1 and drafts.get().quantity == 3 and drafts.get().status == "requested"


def test_without_to_buy_the_shop_staff_get_a_notice():
    space = shop_space("low-b", "shop.reorder")
    switch(space, "inventory.tobuy", on=False)  # test spaces start with every capability on
    seller = shop_manager(space)
    _row, variant = product(space, seller, stock=2)
    variant.reorder_point = 2
    variant.save(update_fields=["reorder_point"])
    variant.on_hand = 2
    assert stock_fell(variant.pk) is None
    assert NotificationEnvelope.objects.filter(event="shop_low_stock", recipient=seller).exists()


@pytest.mark.parametrize("archived", [True, False], ids=["archived", "paused"])
@pytest.mark.parametrize("to_buy", [True, False], ids=["draft", "notice"])
def test_unservable_shop_does_not_draft_or_notify_for_low_stock(archived, to_buy, monkeypatch):
    space = shop_space("low-unservable", "shop.reorder")
    switch(space, "inventory.tobuy", on=to_buy)
    seller = shop_manager(space)
    _row, variant = product(space, seller, stock=2)
    variant.reorder_point = 2
    variant.save(update_fields=["reorder_point"])
    if archived:
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    else:
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    notify = Mock(wraps=notices.staff_notice)
    monkeypatch.setattr(notices, "staff_notice", notify)
    audit_before = AuditLog.objects.filter(makerspace=space).count()

    with TestCase.captureOnCommitCallbacks(execute=True) as callbacks:
        assert stock_fell(variant.pk) is None
    assert callbacks == []
    notify.assert_not_called()
    assert not ToBuyItem.objects.filter(source_shop_variant=variant).exists()
    assert not NotificationEnvelope.objects.filter(makerspace=space, event="shop_low_stock").exists()
    assert AuditLog.objects.filter(makerspace=space).count() == audit_before


def test_reorder_off_does_nothing():
    space = shop_space("low-c", "inventory.tobuy")
    sm = manager(space)
    _row, variant = product(space, sm, stock=1)
    variant.reorder_point = 1
    variant.save(update_fields=["reorder_point"])
    assert stock_fell(variant.pk) is None
    assert not ToBuyItem.objects.filter(source_shop_variant=variant).exists()


def test_marking_the_draft_bought_restocks_the_variant_once_and_records_the_expense():
    from apps.payments.models_ledger_entries import LedgerEntry
    from apps.procurement.services_bought import mark_bought

    space = shop_space("low-d", "shop.reorder", "inventory.tobuy", "finance.ledger")
    switch(space)
    sm = manager(space)
    _row, variant = product(space, sm, stock=0)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", status="requested", name="Restock",
                                    quantity=6, source_shop_variant=variant)
    mark_bought(sm, item, amount=Decimal("300.00"), currency="inr", method="cash")
    variant.refresh_from_db()
    item.refresh_from_db()
    assert variant.on_hand == 6 and item.moved_to_inventory_at is not None
    assert LedgerEntry.objects.filter(makerspace=space, source_id=str(item.pk)).exists() or \
        LedgerEntry.objects.filter(makerspace=space).exists()


def test_low_stock_is_told_again_after_restock_and_a_second_fall():
    space = shop_space("low-again", "shop.reorder")
    switch(space, "inventory.tobuy", on=False)
    seller = shop_manager(space)
    _row, variant = product(space, seller, stock=5)
    variant.reorder_point = 2
    variant.save(update_fields=["reorder_point"])
    for quantity, kind in ((-3, "count"), (3, "restock"), (-4, "count")):
        with TestCase.captureOnCommitCallbacks(execute=True):
            move_stock(variant, actor=seller, kind=kind, quantity=quantity, reason="counted")
    envelopes = NotificationEnvelope.objects.filter(event="shop_low_stock", recipient=seller)
    assert envelopes.count() == 2
