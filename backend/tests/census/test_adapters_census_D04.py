"""Factory integration: valid serializer input and authenticated browser/native writes."""
import pytest
from django.utils import timezone

from tests.census.adapters.d04_requests import MissingAdapter, request_case, serializer_body
from tests.census.adapters.d04_world import seed_world
from tests.census.fixtures_census_D02 import seed_context

pytestmark = [pytest.mark.area_inventory, pytest.mark.area_tenancy]


# Account setup now claims a public handle under the tenant-migration gate lock, which a transaction-wrapped
# test would hold for its whole body. Setup commits first (decision 613 / D09 precedent), then HTTP starts.
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("surface", ("browser", "native"))
def test_serializer_factory_sends_a_valid_request_on_both_surfaces(surface):
    from apps.audit.models import AuditLog
    from apps.admin_api.views_inventory_products import InventoryListCreateView
    from apps.inventory.models import InventoryProduct
    from tests.census.inventory_census_D07 import operations

    routes = [op for op in operations() if op.cls is InventoryListCreateView and op.method == "POST"]
    assert routes, "The factory integration requires the real inventory creation mount."
    with seed_context(transactional=True):
        for op in routes:
            world = seed_world(timezone.now())
            case = request_case(op.path, op.method, world)
            response = case.send(world, surface)
            assert (response.status_code, response.data.get("code")) == (201, None), response.data
            row = InventoryProduct.objects.get(pk=response.data["id"], makerspace=world.space)
            assert (row.name, row.total_quantity, row.available_quantity) == (case.body["name"], 0, 0)
            assert InventoryProduct.objects.filter(makerspace=world.space).count() == 2
            assert AuditLog.objects.filter(makerspace=world.space, action="inventory.created").count() == 1


def test_factory_refuses_unknown_proofs_instead_of_inventing_an_empty_body():
    from rest_framework import serializers
    from types import SimpleNamespace

    class ExternalProof(serializers.Serializer):
        proof = serializers.RegexField(r"^provider-signed-[0-9]+$")

    with pytest.raises(MissingAdapter, match="request contract:.*proof.*invalid"):
        serializer_body(ExternalProof(), SimpleNamespace(values={}))
