"""backend-B24-r2 F8 (decision 2234): a cancelled automatic draft returns only after a restock."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.db.models.query import QuerySet

from apps.inventory import availability_shop
from apps.inventory.models import InventoryProduct
from apps.inventory.restock_mark import rearm
from apps.machines.models import MachineConsumable, MachineConsumablePool
from apps.procurement.models import ToBuyItem
from apps.procurement.restock_declines import decline


@pytest.mark.parametrize("before,after,point,cleared", [
    (2, 3, 5, False), (2, 5, 5, False), (3, 2, 5, False),  # still low
    (2, 6, 5, True), (6, 5, 5, True),  # restocked above the point, or running low from above it
    (9, 6, 5, False), (2, 9, None, False)])
def test_only_crossing_the_point_clears_the_mark(monkeypatch, before, after, point, cleared):
    updates = []
    monkeypatch.setattr(QuerySet, "update", lambda rows, **values: updates.append(values) or 1)
    row = InventoryProduct(pk=4, restock_declined=True)
    rearm(row, before, after, point)
    assert bool(updates) is cleared and row.restock_declined is not cleared


@pytest.mark.parametrize("origin,created_by,table", [
    ({"source_product_id": 1}, None, InventoryProduct), ({"source_product_id": 1}, 9, None),
    ({"source_consumable_id": 1}, None, MachineConsumable), ({"source_consumable_id": 1}, 9, None),
    # A pool's automatic draft carries the person whose job used the material.
    ({"source_pool_id": 1}, None, MachineConsumablePool), ({"source_pool_id": 1}, 9, MachineConsumablePool),
    ({"source_shop_variant_id": 1}, None, None), ({}, None, None)])
def test_only_an_automatic_draft_marks_its_origin(monkeypatch, origin, created_by, table):
    marked = []
    monkeypatch.setattr(QuerySet, "update", lambda rows, **values: marked.append((rows.model, values)) or 1)
    decline(ToBuyItem(created_by_id=created_by, **origin))
    assert marked == ([(table, {"restock_declined": True})] if table else [])


@pytest.mark.parametrize("before,on_hand,drafted", [(6, 5, True), (5, 4, False), (4, 3, False)])
def test_a_shop_variant_is_drafted_only_when_it_crosses(monkeypatch, before, on_hand, drafted):
    """That is why a cancelled shop draft needs no mark: nothing asks again while the count stays low."""
    asked = []
    monkeypatch.setattr(availability_shop.transaction, "on_commit", lambda run, robust: asked.append(run))
    availability_shop._after_drop(
        SimpleNamespace(pk=1, linked_product_id=None, reorder_point=5, on_hand=on_hand), before)
    assert bool(asked) is drafted


def _world(slug):
    from rest_framework.test import APIClient

    from tests.return_helpers import make_member, make_space
    from tests.shop.helpers import switch
    space = make_space(slug)
    space.enabled_modules = sorted({*space.enabled_modules, "machines"})
    space.save(update_fields=["enabled_modules"])
    for key in ("inventory.tobuy", "machines.tobuy"):
        switch(space, key)
    staff = make_member(slug, space)
    api = APIClient()
    api.force_authenticate(staff)
    return space, staff, api


def _product(space, staff):
    from apps.inventory import availability
    from tests.return_helpers import make_product
    row = make_product(space, name="Glue", is_consumable=True, reorder_point=5, total_quantity=6, available_quantity=6)

    def use(amount):
        fresh = InventoryProduct.objects.get(pk=row.pk)
        availability.consume_available(fresh, amount, reason="used", actor=staff)

    def restock(amount):
        fresh = InventoryProduct.objects.get(pk=row.pk)
        availability.adjust_quantities(fresh, delta_available=amount, delta_damaged=0, delta_lost=0,
                                       reason="restock", actor=staff)
    return {"source_product": row}, use, restock


def _machine(space, staff):
    from apps.machines.models import Machine, MachineType
    kind = MachineType.objects.create(makerspace=space, slug="b24-laser", name="Laser")
    return Machine.objects.create(makerspace=space, name="Laser", machine_type=kind)


def _consumable(space, staff):
    from apps.machines.services_consumables import log_consumption
    machine = _machine(space, staff)
    row = MachineConsumable.objects.create(machine=machine, measurement="grams", label="Resin", remaining=6,
                                           low_threshold=5)

    def restock(amount):
        fresh = MachineConsumable.objects.select_for_update().get(pk=row.pk)
        before, fresh.remaining = fresh.remaining, fresh.remaining + amount
        fresh.save(update_fields=["remaining"])
        rearm(fresh, before, fresh.remaining, fresh.low_threshold)
    return {"source_consumable": row}, lambda amount: log_consumption(machine, staff, row, quantity=amount), restock


def _pool(space, staff):
    from apps.machines import service_consumable_pools as pools
    row = MachineConsumablePool.objects.create(makerspace=space, material="PLA", initial_grams=100, remaining_grams=6,
                                               low_threshold_grams=5, created_by=staff)

    def move(amount):
        pools._apply(pools._locked_pool(row), staff, kind="manual", delta=Decimal(amount), reason="count")
    return {"source_pool": row}, lambda amount: move(-amount), move


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("make", [_product, _consumable, _pool])
@pytest.mark.parametrize("how", ["cancel", "delete"])
def test_a_declined_draft_returns_only_after_a_restock(make, how):
    from django.db import transaction

    from apps.procurement.auto_drafts import sweep_auto_drafts
    space, staff, api = _world(f"b24-decline-{make.__name__.strip('_')}-{how}")
    origin, use, restock = make(space, staff)
    drafts = ToBuyItem.objects.filter(**origin).exclude(status="cancelled")

    def run(step, amount):
        with transaction.atomic():
            step(amount)

    run(use, 1)
    item = drafts.get()
    path = f"/api/v1/procurement/to-buy/{item.pk}"
    reply = api.patch(path, {"status": "cancelled"}, format="json") if how == "cancel" else api.delete(path)
    assert reply.status_code in (200, 204), reply.data
    run(use, 1)
    for _ in range(2):
        sweep_auto_drafts(space, limit=10)
    run(restock, 1)  # still at the point: not restocked yet
    sweep_auto_drafts(space, limit=10)
    assert not drafts.exists()
    run(restock, 5)
    run(use, 6)
    sweep_auto_drafts(space, limit=10)
    assert drafts.count() == 1
