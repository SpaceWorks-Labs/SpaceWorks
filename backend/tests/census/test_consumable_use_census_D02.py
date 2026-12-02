"""Linked consumable use exercises real scoping, tenant key preparation and stock math."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.inventory.models_equipment_proposals import (
    EquipmentConsumablePlan, EquipmentConsumableUseReceipt, EquipmentKitTemplate, EquipmentKitVersion,
)
from apps.operations.models import InventoryAdjustment
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_audit]
CASES = {"apps.inventory.views_consumables.ConsumableUseView:POST": ("same", "changed")}


@pytest.mark.parametrize("attempt", ["same", "changed"])
def test_linked_consumable_replay_keeps_one_adjustment_and_changed_quantity_conflicts(replay_world, attempt):
    world = replay_world
    product = make_product(world.space, is_consumable=True, total_quantity=10, available_quantity=10)
    lines = [{"product_id": product.pk, "quantity_per_person": 2, "kind": "consumable"}]
    kit = EquipmentKitTemplate.objects.create(makerspace=world.space, name="D02 kit", published_for_contexts=True)
    version = EquipmentKitVersion.objects.create(template=kit, version=1, name="D02 kit", lines=lines)
    plan = EquipmentConsumablePlan.objects.create(makerspace=world.space, borrower=world.actor,
                                                 kit_version=version, lines=lines)
    url = reverse("admin-consumable-use", kwargs={"makerspace_id": world.space.pk, "pk": product.pk})
    command = request(world, url, values={"operation_id": str(uuid4()), "plan_id": plan.pk,
                                         "quantity": 2, "note": "D02 use"})
    different = command.changed({"quantity": 3})
    first = command.send()
    assert (first.status_code, first.data) == (200, {"status": "recorded", "replayed": False}), first.data
    receipt = EquipmentConsumableUseReceipt.objects.get(makerspace=world.space, operation_id=command.body["operation_id"])
    assert (receipt.creator_id, receipt.product_id, receipt.plan_id, receipt.quantity) == (
        world.actor.pk, product.pk, plan.pk, 2)
    assert InventoryAdjustment.objects.filter(pk=receipt.adjustment_id, product=product, delta_available=-2).count() == 1
    product.refresh_from_db()
    assert (product.available_quantity, product.total_quantity) == (8, 8)
    before = command.effects()
    replay = command.send()
    assert (replay.status_code, replay.data) == (200, {"status": "recorded", "replayed": True})
    unchanged(before)
    if attempt == "changed":
        refused = different.send()
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before)
