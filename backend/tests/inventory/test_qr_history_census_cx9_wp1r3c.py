"""Every product/unit QR-history projection: identity redaction, roles and tenant scope."""
import pytest
from django.urls import reverse

from apps.boxes.models import QrCode, QrScanEvent
from apps.inventory.models import InventoryAsset
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.qr_census_support_cx9_wp1r3c import operations, rows, world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_management, pytest.mark.area_scanner]
OPS = operations("history")


def test_every_history_route_has_an_exact_projection_case():
    assert set(OPS) == {("admin-inventory-qr-history", "GET"), ("admin-inventory-asset-qr-history", "GET")}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_all_history_projections_preserve_immutable_scans_and_exact_role_admission(native, operation):
    space, owner, _, product, _, original = world(native)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Unit")
    unit = operation[0] == "admin-inventory-asset-qr-history"
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk) if unit else original
    events = [QrScanEvent.objects.create(makerspace=space, actor=owner, qr_code=qr, context=context)
              for context in QrScanEvent.Context.values]
    qr.status = "revoked"
    qr.save(update_fields=["status"])
    endpoint = reverse(operation[0], args=[asset.pk if unit else product.pk])
    for index, role in enumerate(ROLE_CATALOG):
        actor = staff_account(space, f"r3c-history-{index}", role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        before = rows()
        with no_domain_writes():
            response = send(client, "GET", endpoint)
        if role.slug in {"space_manager", "inventory_manager", "handover"}:
            assert response_pair(response) == (200, None)
            assert response.data == {"asset" if unit else "product": asset.pk if unit else product.pk,
                "scans": [{"id": f"qr-{event.pk}", "source": "qr_scan", "context": event.context,
                           "actor": owner.pk, "created_at": event.created_at} for event in reversed(events)]}
            assert qr.payload not in response.content.decode()
        else:
            # 593: staff with standing but without the action get 403; only the role-less member web case conceals.
            assert response_pair(response) == ((403, "permission_denied") if native or role.slug != "member"
                                              else (404, "not_found"))
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_each_history_operation_restores_same_rows_after_its_catalogue_or_master_gate(native, operation):
    space, actor, client, product, _, qr = world(native)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Unit")
    unit = operation[0] == "admin-inventory-asset-qr-history"
    if unit:
        qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
    QrScanEvent.objects.create(makerspace=space, actor=actor, qr_code=qr, context="issue")
    endpoint = reverse(operation[0], args=[asset.pk if unit else product.pk])
    baseline = send(client, "GET", endpoint)
    assert response_pair(baseline) == (200, None)
    before = rows()
    for key in ("public_inventory", "loans.enabled"):
        original = switch(space, key)
        with no_domain_writes():
            response = send(client, "GET", endpoint)
        assert response_pair(response) == (404, "module_disabled")
        assert response.data["module"] == "public_inventory"
        assert rows() == before
        switch(space, key, original=original)
        with no_domain_writes():
            restored = send(client, "GET", endpoint)
        assert response_pair(restored) == (200, None)
        assert restored.data == baseline.data
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_history_foreign_and_restricted_principals_cannot_read_or_change_scan_evidence(native, operation):
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for
    space, owner, client, product, _, _ = world(native)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Unit")
    endpoint = reverse(operation[0], args=[asset.pk if "asset-qr" in operation[0] else product.pk])
    other = live_space("r3c-history-other", MODULE_KEYS)
    outsider = staff_account(other, "r3c-history-outsider", "space_manager")
    foreign = client_for(outsider, other, native)
    before = rows()
    with no_domain_writes():
        response = send(foreign, "GET", endpoint)
    assert response_pair(response) == ((403, "permission_denied") if native else (404, "not_found"))
    assert rows() == before
    for status in ("restricted", "suspended"):
        owner.access_status = status
        owner.save(update_fields=["access_status"])
        before = rows()  # the status change itself queues an authority notice audit row; the request must add nothing
        with no_domain_writes():
            response = send(client, "GET", endpoint)
        assert response_pair(response) == ((401, f"account_{status}") if native else (403, "permission_denied"))
        assert rows() == before
