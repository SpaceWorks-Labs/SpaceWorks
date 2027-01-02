"""Unit-body links and QR reassignment keep parent/tenant and transfer authority."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.inventory.models import InventoryAsset
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_asset_routes_cx9_wp1r3a import seeded
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.census_support_cx9_wp1r3a import audit_delta, operations
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]


def test_asset_link_operation_methods_stay_mounted():
    assert operations("apps.boxes.api_views_qr", classes=("QrRebindTargetView",)) == (("qr-rebind-target", "POST"),)
    assert operations("apps.boxes.api_views_external") == (("qr-external-assign", "POST"),)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_role_rebinding_a_unit_is_scoped_and_cross_space_movement_is_platform_only(native):
    space, _, product, asset = seeded(native)
    replacement = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Replacement")
    other = make_space("r3a-asset-link-other")
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
    url = reverse("qr-rebind-target", args=[qr.pk])
    for role in ROLE_CATALOG:
        actor = staff_account(space, "r3a-unit-rebind-" + role.slug, role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        for cross in (False, True):
            with rolled_back():
                body = {"target_type": "asset", "target_id": asset.pk if cross else replacement.pk}
                if cross:
                    body["destination_makerspace_id"] = other.pk
                before, audits = snapshot(), AuditLog.objects.count()
                manager = role.slug in {"space_manager", "inventory_manager"}
                if not manager or cross:
                    with no_domain_writes():
                        response = send(client, "POST", url, body)
                    assert response_pair(response) == ((404, "not_found") if role.slug == "member" and not native else (403, "permission_denied"))  # 593(1)/733/744: staff 403, web member 404
                    assert snapshot() == before
                else:
                    response = send(client, "POST", url, body)
                    assert response_pair(response) == (200, None)
                    saved = QrCode.objects.get(pk=qr.pk)
                    assert (saved.makerspace_id, saved.target_type, saved.target_id) == (space.pk, "asset", replacement.pk)
                    assert list(QrScanEvent.objects.filter(qr_code=qr).values_list("actor_id", "context")) == [(actor.pk, "reassignment")]
                    assert audit_delta(audits) == ["qr.rebound"]
                    assert AuditLog.objects.order_by("pk").last().meta == {
                        "old_makerspace_id": space.pk, "old_target_type": "asset", "old_target_id": asset.pk,
                        "new_makerspace_id": space.pk, "new_target_type": "asset", "new_target_id": replacement.pk, "new_name": ""}
                    assert snapshot()["inventory.InventoryProduct"] == before["inventory.InventoryProduct"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_unit_box_body_substitution_never_accepts_a_foreign_container(native):
    space, client, _, asset = seeded(native)
    other = make_space("r3a-foreign-unit-box")
    foreign = Box.objects.create(makerspace=other, label="Private")
    before = snapshot()
    with no_domain_writes():
        response = send(client, "PATCH", reverse("admin-inventory-asset-detail", args=[asset.pk]), {"box": foreign.pk})
    assert response.status_code == 400
    assert response.data == {"box": ["Container is not in this makerspace."]}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_external_unit_labels_and_creation_have_every_roles_exact_authority_and_own_gate(native):
    from apps.boxes.serializers_external import ExternalQrAssignSerializer
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    fields = ExternalQrAssignSerializer().fields
    assert {name for name in fields if name.endswith("_id") or name.startswith("create_")} == {
        "makerspace_id", "product_id", "asset_id", "create_product", "create_asset"}
    space, _, product, asset = seeded(native)
    url = reverse("qr-external-assign")
    for role in ROLE_CATALOG:
        actor = staff_account(space, "r3a-unit-external-" + role.slug, role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        for creating in (False, True):
            with rolled_back():
                body = {"makerspace_id": space.pk, "value": "R3A-EXTERNAL"}
                body.update({"create_asset": {"product_id": product.pk, "asset_tag": "New 工具"}} if creating else {"asset_id": asset.pk})
                before, audits = snapshot(), AuditLog.objects.count()
                manager = role.slug in {"space_manager", "inventory_manager"}
                if not manager:
                    with no_domain_writes():
                        response = send(client, "POST", url, body)
                    assert response_pair(response) == (
                        (403, "permission_denied") if role.slug != "member" or native else (404, "not_found"))
                    assert snapshot() == before
                    continue
                original = switch(space, "asset_units")
                with no_domain_writes():
                    response = send(client, "POST", url, body)
                assert response_pair(response) == (404, "module_disabled")
                assert response.data["module"] == "asset_units"
                assert snapshot() == before
                switch(space, "asset_units", original=original)
                response = send(client, "POST", url, body)
                assert response_pair(response) == (201, None)
                stored = InventoryAsset.objects.get(pk=response.data["target"]["id"])
                assert (stored.makerspace_id, stored.product_id) == (space.pk, product.pk)
                assert stored.asset_tag == ("New 工具" if creating else asset.asset_tag)
                assert InventoryAsset.objects.filter(product=product).count() == (2 if creating else 1)
                product.refresh_from_db()
                assert (product.available_quantity, product.total_quantity) == ((2, 2) if creating else (1, 1))
                assert audit_delta(audits) == (["asset_units.generated", "qr.external_assigned"] if creating else ["qr.external_assigned"])


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_each_unit_link_rejects_a_foreign_body_target(native):
    from tests.return_helpers import make_product
    space, client, _, asset = seeded(native)
    other = make_space("r3a-foreign-unit-target")
    product = make_product(other, tracking_mode="individual", total_quantity=1, available_quantity=1)
    foreign = InventoryAsset.objects.create(makerspace=other, product=product, asset_tag="Foreign")
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
    for name, body in (
        ("qr-external-assign", {"makerspace_id": space.pk, "value": "FOREIGN-UNIT", "asset_id": foreign.pk}),
        ("qr-external-assign", {"makerspace_id": space.pk, "value": "FOREIGN-PARENT",
                                "create_asset": {"product_id": product.pk, "asset_tag": "New"}}),
        ("qr-rebind-target", {"target_type": "asset", "target_id": foreign.pk}),
    ):
        before = snapshot()
        url = reverse(name, args=[qr.pk]) if name == "qr-rebind-target" else reverse(name)
        with no_domain_writes():
            response = send(client, "POST", url, body)
        assert response_pair(response) == (404, "not_found")
        assert snapshot() == before


def test_platform_cross_tenant_unit_move_has_exact_admission_quantities_and_audit():
    from tests.test_qr_asset_move_core import _move_payload, _move_response, _move_setup
    source, destination, actor, product, asset, qr = _move_setup("r3a-platform-unit-move")
    baseline = AuditLog.objects.count()
    response = _move_response(actor, qr, _move_payload(asset, destination, new_name="Transferred 工具"))
    assert response_pair(response) == (200, None)
    asset.refresh_from_db()
    qr.refresh_from_db()
    product.refresh_from_db()
    assert (asset.makerspace_id, asset.box_id, asset.public_self_checkout_enabled, asset.asset_tag) == (
        destination.pk, None, False, "Transferred 工具")
    assert (qr.makerspace_id, qr.target_id, qr.target_type) == (destination.pk, asset.pk, "asset")
    assert (product.available_quantity, product.total_quantity) == (0, 0)
    assert (asset.product.available_quantity, asset.product.total_quantity) == (1, 1)
    assert audit_delta(baseline) == ["inventory.quantity_adjusted", "inventory.quantity_adjusted", "inventory.asset_moved_makerspace"]
    assert list(QrScanEvent.objects.filter(qr_code=qr).values_list("makerspace_id", "actor_id", "context")) == [
        (destination.pk, actor.pk, "reassignment")]
