"""A refused relation probe must first have a working local control request."""
import pytest

from apps.audit.models import AuditLog
from tests.census.adapters.d07_factory import related_request
from tests.census.inventory_census_D07 import answer
from tests.census.test_related_census_D07 import (
    related_world, writes, writable_relations,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_tenancy]


@pytest.mark.parametrize("op", writes(), ids=lambda op: op.method + ":" + op.path)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_serializer_factory_local_control_reaches_real_write_and_one_audit(op, transport, related_world):
    actor = related_world.actors["space_manager"]
    name = next(iter(writable_relations(op, actor)))
    prepared = related_request(op, related_world, name, transport)
    before = set(AuditLog.objects.values_list("pk", flat=True))
    response = prepared.send()
    assert answer(response) == ((201, None) if op.method == "POST" else (200, None)), response.data
    from apps.admin_api.views_assets import InventoryAssetDetailView
    action = "inventory.created" if op.method == "POST" else (
        "inventory.asset_updated" if op.cls is InventoryAssetDetailView else "inventory.updated")
    rows = AuditLog.objects.exclude(pk__in=before).exclude(action="rls.capability_used")
    assert list(rows.values_list("action", "actor_id", "makerspace_id")) == [
        (action, actor.pk, related_world.home.pk)]
