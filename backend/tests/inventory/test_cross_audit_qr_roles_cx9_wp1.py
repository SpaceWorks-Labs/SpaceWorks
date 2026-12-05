"""Round 2: actual QR and unit routes, with independent fixed-role expectations."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode, QrScanEvent
from apps.inventory.models import InventoryAsset
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import ROLES, role_client
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units,
              pytest.mark.area_scanner, pytest.mark.area_qr_management]
COMMANDS = ["generate", "asset_qr", "tools", "external", "resolve", "scan", "print", "revoke"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("slug", ROLES)
@pytest.mark.parametrize("operation", COMMANDS)
def test_qr_methods_and_unit_writers_enforce_each_roles_exact_action(native, slug, operation):
    space, _, _ = object_world(native)
    actor = staff_account(space, "wp1-qr-role", slug)
    client = role_client(actor, space, native, slug == "member")
    unit = operation in {"generate", "asset_qr"}
    product = make_product(space, tracking_mode="individual" if unit else "quantity",
                           total_quantity=1 if unit else 10, available_quantity=1 if unit else 10)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="WP1-UNIT") if unit else None
    qr = None
    if operation in {"resolve", "scan", "print", "revoke"}:
        qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    method, body, action = "POST", {}, None
    if operation == "generate":
        url, body, action = reverse("asset-generate", args=[product.pk]), {"count": 1}, "asset_units.generated"
    elif operation == "asset_qr":
        url, action = reverse("asset-qr", args=[asset.pk]), "qr.asset_created"
    elif operation == "tools":
        url, body, action = reverse("qr-tools"), {"makerspace_id": space.pk, "product_id": product.pk}, "qr.tool_created"
    elif operation == "external":
        url, body, action = reverse("qr-external-assign"), {
            "makerspace_id": space.pk, "product_id": product.pk, "value": "WP1-EXTERNAL"}, "qr.external_assigned"
    elif operation in {"resolve", "scan"}:
        url = reverse(f"qr-{operation}")
        body = {"makerspace_id": space.pk, "payload": qr.payload, "context": "issue"}
        # A resolve records its immutable scanner-lookup scan and the qr.scanned audit entry together.
        action = "qr.scanned"
    else:
        url = reverse(f"qr-{operation}", args=[qr.pk])
        method = "GET" if operation == "print" else "POST"
        action = "qr.revoked" if operation == "revoke" else None
    before, audits = snapshot(), AuditLog.objects.count()
    allowed = slug in {"space_manager", "inventory_manager"} or operation == "resolve" and slug == "handover"
    if not allowed:
        with no_domain_writes():
            response = send(client, method, url, body)
        # Native member grants stop at the route gate before scoped lookup. 622: local staff with standing
        # but without MANAGE_QR get 403 on the asset-unit QR routes (generate / asset_qr) after the module gate.
        # 593(1)/733/744 (reviewed product fix, boxes.access): staff with standing but without MANAGE_QR get 403 on
        # resolve / scan / print / revoke too; a web member has no staff standing, so 404.
        denied = native and slug == "member" or (unit or operation in {"resolve", "scan", "print", "revoke"}) and slug != "member"
        assert response_pair(response) == ((403, "permission_denied") if denied else (404, "not_found"))
        assert snapshot() == before
        return
    response = send(client, method, url, body)
    assert response_pair(response) == (200 if operation in {"resolve", "print", "revoke"} else 201, None)
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ([action] if action else [])
    if operation == "generate":
        assert [row["id"] for row in response.data["assets"]] == [asset.pk]
        assert InventoryAsset.objects.filter(product=product).count() == 1
        product.refresh_from_db()
        assert (product.total_quantity, product.available_quantity, product.issued_quantity) == (1, 1, 0)
    elif operation in {"resolve", "scan"}:
        scan = QrScanEvent.objects.get(qr_code=qr)
        assert (scan.makerspace_id, scan.actor_id, scan.context) == (
            space.pk, actor.pk, "scanner_lookup" if operation == "resolve" else "issue")
        assert response.data["qr"]["id"] == qr.pk
    elif operation == "print":
        assert (response.data["payload"], response.data["target"]["id"]) == (qr.payload, product.pk)
        assert "<svg" in response.data["svg"]
        assert snapshot() == before
    elif operation == "revoke":
        qr.refresh_from_db()
        assert (qr.status, response.data["status"]) == ("revoked", "revoked")
    else:
        target_type, target_id = ("asset", asset.pk) if operation == "asset_qr" else ("product", product.pk)
        stored = QrCode.objects.get(makerspace=space, target_type=target_type, target_id=target_id)
        data = response.data["qr"] if operation == "external" else response.data
        assert (data["id"], stored.created_by_id) == (stored.pk, actor.pk)
