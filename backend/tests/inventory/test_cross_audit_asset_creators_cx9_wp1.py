"""CX9 WP1: generation's fixed bound, exact QR cardinality and rollback."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.inventory.models import InventoryAsset
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units,
              pytest.mark.area_qr_management, pytest.mark.area_scanner]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("count,message", [(0, "Ensure this value is greater than or equal to 1."),
                                         (201, "Ensure this value is less than or equal to 200.")])
def test_generation_outside_fixed_bound_attempts_no_write(native, count, message):
    space, client, _ = object_world(native)
    product = make_product(space)
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse("asset-generate", args=[product.pk]), {"count": count}, format="json")
    assert response.status_code == 400
    assert response.data == {"count": [message]}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_generation_200_creates_exact_units_qrs_stock_and_one_audit(native):
    space, client, _ = object_world(native)
    product = make_product(space, tracking_mode="individual", total_quantity=0, available_quantity=0)
    before = AuditLog.objects.count()
    response = client.post(reverse("asset-generate", args=[product.pk]),
        {"count": 200, "name_prefix": "Bench unit", "serial_numbers": [f"SN-{i}" for i in range(200)]}, format="json")
    assert response_pair(response) == (201, None)
    ids = list(InventoryAsset.objects.filter(product=product).order_by("pk").values_list("pk", flat=True))
    assert len(ids) == 200
    assert [row["id"] for row in response.data["assets"]] == ids
    assert list(InventoryAsset.objects.filter(product=product).order_by("pk").values_list("serial_number", flat=True)) == [f"SN-{i}" for i in range(200)]
    assert list(QrCode.objects.filter(makerspace=space, target_type="asset").order_by("target_id").values_list("target_id", flat=True)) == ids
    product.refresh_from_db()
    assert (product.tracking_mode, product.total_quantity, product.available_quantity) == ("individual", 200, 200)
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == ["asset_units.generated"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_assigning_missing_qr_to_existing_asset_uses_no_new_asset_slot(native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, client, _ = object_world(native)
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Existing unit")
    space.resource_limit_overrides = {"assets": 1}
    space.save(update_fields=["resource_limit_overrides"])
    response = client.post(reverse("asset-generate", args=[product.pk]), {"count": 1}, format="json")
    assert response_pair(response) == (201, None)
    assert [row["id"] for row in response.data["assets"]] == [asset.pk]
    assert InventoryAsset.objects.filter(product=product).count() == 1
    before = snapshot()
    refused = client.post(reverse("asset-generate", args=[product.pk]), {"count": 1}, format="json")
    assert response_pair(refused) == (400, "limit_reached")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ["qr-resolve", "qr-scan"])
@pytest.mark.parametrize("target", ["missing", "revoked", "foreign"])
def test_scanner_refuses_unusable_payload_without_scan_audit_or_quantity_write(native, route, target):
    from tests.return_helpers import make_space
    space, client, _ = object_world(native)
    owner = make_space("wp1-scan-foreign") if target == "foreign" else space
    product = make_product(owner)
    qr = QrCode.objects.create(makerspace=owner, target_type="product", target_id=product.pk,
        status="revoked" if target == "revoked" else "active")
    payload = "NONEXISTENT-QR" if target == "missing" else qr.payload
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route), {"makerspace_id": space.pk, "payload": payload,
                                                "context": "issue"}, format="json")
    # A revoked label says so to staff of its space (journeys-leads-2 L1).
    assert response_pair(response) == (404, "qr_revoked" if target == "revoked" else "not_found")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("destination", ["existing", "new"])
def test_unit_generation_cannot_write_print_batch_while_that_module_is_off(native, destination):
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    from apps.operations.models import QrPrintBatch
    space, client, objects = object_world(native)
    product = make_product(space, tracking_mode="individual", total_quantity=0, available_quantity=0)
    body = {"count": 1, "print_batch_id": objects["batch"].pk} if destination == "existing" else {
        "count": 1, "create_print_batch": True}
    original = switch(space, "qr_print_batches")
    before = snapshot()
    response = client.post(reverse("asset-generate", args=[product.pk]), body, format="json")
    assert response_pair(response) == (404, "module_disabled")
    assert response.data["module"] == "qr_print_batches"
    assert snapshot() == before
    switch(space, "qr_print_batches", original=original)
    restored = client.post(reverse("asset-generate", args=[product.pk]), body, format="json")
    assert response_pair(restored) == (201, None)
    batch = QrPrintBatch.objects.get(pk=restored.data["print_batch_id"])
    assert (batch.makerspace_id, batch.items.count()) == (space.pk, 1)
    assert batch.items.get().qr_code.target_id == restored.data["assets"][0]["id"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_repeated_lookup_records_two_immutable_observations_without_moving_stock(native):
    from apps.boxes.models import QrScanEvent
    from apps.accounts.models import User
    space, client, _ = object_world(native)
    actor = User.objects.get(username="sx-real-object-manager")
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    before = AuditLog.objects.count()
    for _ in range(2):
        response = client.post(reverse("qr-resolve"), {"makerspace_id": space.pk, "payload": qr.payload}, format="json")
        assert response_pair(response) == (200, None)
        assert response.data["qr"]["id"] == qr.pk
    assert list(QrScanEvent.objects.filter(qr_code=qr).order_by("pk").values_list("context", "actor_id")) == [
        ("scanner_lookup", actor.pk), ("scanner_lookup", actor.pk)]
    # decision 638: each resolve audits qr.scanned with its scan row - exact entries, one per observation.
    entries = list(AuditLog.objects.order_by("pk")[before:])
    scans = list(QrScanEvent.objects.filter(qr_code=qr).order_by("pk"))
    assert [(e.action, e.actor_id, e.makerspace_id, e.target_type, e.target_id, e.meta) for e in entries] == [
        ("qr.scanned", actor.pk, space.pk, "boxes.qrcode", str(qr.pk),
         {"context": "scanner_lookup", "scan_id": scan.pk}) for scan in scans]
    product.refresh_from_db()
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == (10, 0, 0)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", ["asset_units", "loans.enabled"])
@pytest.mark.parametrize("operation", ["generate", "asset_qr", "external_qr"])
def test_unit_label_writers_restore_same_subject_after_each_gate(native, key, operation):
    from tests.operations.route_support_cx11b_g4 import cycle, outsider, send
    space, client, _ = object_world(native)
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Retained unit")
    if operation == "generate":
        url, body, action = reverse("asset-generate", args=[product.pk]), {"count": 1}, "asset_units.generated"
    elif operation == "asset_qr":
        url, body, action = reverse("asset-qr", args=[asset.pk]), {}, "qr.asset_created"
    else:
        url, body, action = reverse("qr-external-assign"), {
            "makerspace_id": space.pk, "asset_id": asset.pk, "value": "WP1-RETAINED-UNIT"}, "qr.external_assigned"

    def check(response):
        qr = QrCode.objects.get(makerspace=space, target_type="asset", target_id=asset.pk, status="active")
        assert InventoryAsset.objects.filter(product=product).count() == 1
        product.refresh_from_db()
        assert (product.total_quantity, product.available_quantity, product.issued_quantity) == (1, 1, 0)
        if operation == "generate":
            assert [unit["id"] for unit in response.data["assets"]] == [asset.pk]
        elif operation == "asset_qr":
            assert response.data["id"] == qr.pk
        else:
            assert (response.data["qr"]["id"], response.data["created"]) == (qr.pk, True)

    foreign = outsider(native)
    cycle(space, key, lambda: send(client, "POST", url, body), check, on=(201, None),
          refusal_key="asset_units", audit=(action,),
          foreign=lambda: send(foreign, "POST", url, body), foreign_native=native)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("target", ["missing", "foreign"])
def test_generation_batch_substitution_is_typed_not_found_and_rolls_back(native, target):
    from apps.operations.models import QrPrintBatch
    from tests.return_helpers import make_space
    space, client, _ = object_world(native)
    product = make_product(space)
    batch_id = 99999999 if target == "missing" else QrPrintBatch.objects.create(
        makerspace=make_space("wp1-batch-foreign"), title="Other tenant").pk
    before = snapshot()
    client.raise_request_exception = False
    response = client.post(reverse("asset-generate", args=[product.pk]),
        {"count": 1, "print_batch_id": batch_id}, format="json")
    assert response_pair(response) == (404, "not_found")
    assert snapshot() == before
