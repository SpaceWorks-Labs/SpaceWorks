"""Every real external-assignment selector, including the two atomic creators."""
import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from apps.boxes.serializers_external import ExternalQrAssignSerializer
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.qr_census_support_cx9_wp1r3c import actions, audit_cursor, rows, world
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_management, pytest.mark.area_scanner]
SELECTORS = tuple(key for key in ExternalQrAssignSerializer().fields if key not in {"makerspace_id", "value"})


def body_for(selector, space, product, target):
    product.tracking_mode = "individual"
    product.save(update_fields=["tracking_mode"])
    unit = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Existing")
    value = {"product_id": target.pk, "asset_id": unit.pk,
        "create_product": {"name": "New tool", "total_quantity": 1, "available_quantity": 1},
        "create_asset": {"product_id": product.pk, "asset_tag": "New unit"}}[selector]
    return {"makerspace_id": space.pk, "value": "Legacy-Ω", selector: value}


def test_external_selectors_are_discovered_from_the_real_serializer():
    assert set(SELECTORS) == {"product_id", "asset_id", "create_product", "create_asset"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("selector", SELECTORS)
def test_each_external_selector_has_exact_authority_rows_audits_and_replay(native, selector):
    space, _, _, product, target, _ = world(native)
    body = body_for(selector, space, product, target)
    url = reverse("qr-external-assign")
    for index, role in enumerate(ROLE_CATALOG):
        actor = staff_account(space, f"r3c-external-role-{index}", role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        before = rows()
        with rolled_back():
            if role.slug not in {"space_manager", "inventory_manager"}:
                with no_domain_writes():
                    response = send(client, "POST", url, body)
                assert response_pair(response) == ((403, "permission_denied") if native and role.slug == "member"
                                                  else (404, "not_found"))
                assert rows() == before
                continue
            cursor = audit_cursor()
            response = send(client, "POST", url, body)
            assert response_pair(response) == (201, None)
            qr = QrCode.objects.get(pk=response.data["qr"]["id"])
            assert (qr.makerspace_id, qr.external_value, qr.created_by_id) == (space.pk, "Legacy-Ω", actor.pk)
            expected = (["inventory.created"] if selector == "create_product" else
                        ["asset_units.generated"] if selector == "create_asset" else []) + ["qr.external_assigned"]
            assert actions(cursor) == expected
            created = rows()
            replay = send(client, "POST", url, body)
            if selector == "create_product":
                assert response_pair(replay) == (409, "already_assigned")
                assert replay.data["qr_id"] == qr.pk
            elif selector == "create_asset":
                assert response_pair(replay) == (400, None)
                assert replay.data == {"create_asset": ["An asset with that tag already exists."]}
            else:
                assert response_pair(replay) == (200, None)
                assert (replay.data["created"], replay.data["qr"]["id"]) == (False, qr.pk)
            assert rows() == created
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("selector", [key for key in SELECTORS if key.startswith("create_")])
def test_each_external_creator_refuses_at_its_real_resource_quota_without_orphans(native, selector):
    space, _, client, product, target, _ = world(native)
    body = body_for(selector, space, product, target)
    key = "products" if selector == "create_product" else "assets"
    model = InventoryProduct if key == "products" else InventoryAsset
    space.resource_limit_overrides = {key: model.objects.filter(makerspace=space).count()}
    space.save(update_fields=["resource_limit_overrides"])
    before = rows()
    response = send(client, "POST", reverse("qr-external-assign"), body)
    assert response_pair(response) == (400, "limit_reached")
    assert rows() == before
