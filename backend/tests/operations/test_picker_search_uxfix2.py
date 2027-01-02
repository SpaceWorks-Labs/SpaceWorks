"""UX-PRO-FIX-2 R3: container and asset pickers search on the server instead of loading 1000 rows.

`q` (and `active` on containers) only narrow the tenant-scoped list; another space's rows never appear.
"""
import pytest
from django.urls import reverse

from apps.boxes.models import Box
from apps.inventory.models import InventoryAsset
from tests.modules.switch_matrix_object_helpers import object_world
from tests.return_helpers import make_product
from tests.accounts.test_member_identity_p9 import make_space

pytestmark = pytest.mark.django_db


def _labels(response):
    assert response.status_code == 200, response.data
    return sorted(row["label"] for row in response.data["results"])


def test_container_q_and_active_narrow_the_scoped_list():
    space, client, _objects = object_world(False)
    Box.objects.create(makerspace=space, label="Laser bin", location="Back wall")
    Box.objects.create(makerspace=space, label="Spare parts", location="Laser room", is_active=False)
    Box.objects.create(makerspace=make_space("uxfix2-foreign"), label="Laser foreign")
    url = reverse("containers", kwargs={"makerspace_id": space.pk})

    assert _labels(client.get(url, {"q": "laser"})) == ["Laser bin", "Spare parts"]  # label or location
    assert _labels(client.get(url, {"q": "laser", "active": "true"})) == ["Laser bin"]
    assert _labels(client.get(url, {"q": "laser", "active": "false"})) == ["Spare parts"]
    assert "Laser foreign" not in _labels(client.get(url, {"page_size": 1000}))
    code = Box.objects.get(label="Laser bin").code
    assert _labels(client.get(url, {"q": code})) == ["Laser bin"]


def test_asset_q_matches_tag_or_serial_for_this_product_only():
    space, client, _objects = object_world(False)
    product = make_product(space, tracking_mode="individual", total_quantity=3, available_quantity=3)
    other = make_product(space, name="Other", tracking_mode="individual", total_quantity=1, available_quantity=1)
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="DRILL-001", serial_number="SN-ALPHA")
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="DRILL-002", serial_number="SN-BETA")
    InventoryAsset.objects.create(makerspace=space, product=other, asset_tag="DRILL-003")
    url = reverse("admin-inventory-assets", args=[product.pk])

    tags = lambda response: [row["asset_tag"] for row in response.data["results"]]  # noqa: E731
    assert tags(client.get(url, {"q": "002"})) == ["DRILL-002"]
    assert tags(client.get(url, {"q": "alpha"})) == ["DRILL-001"]
    assert tags(client.get(url, {"q": "drill"})) == ["DRILL-001", "DRILL-002"]
