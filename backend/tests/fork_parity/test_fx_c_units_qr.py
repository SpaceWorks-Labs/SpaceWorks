"""Inventory unit retirement, label safety and generation replay regressions."""
import pytest
from django.db import connection, transaction
from django.db.models import QuerySet
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.hardware_requests.models import HardwareRequestItemAsset, PublicToolLoan
from apps.inventory import availability, tracking_conversion
from apps.inventory.models import InventoryAsset
from apps.makerspaces.limits_usage import _assets as asset_usage
from apps.makerspaces.models import MakerspaceMembership
from apps.operations.models import QrPrintBatch
from apps.operations.reports_inventory import _assets as report_assets
from apps.procurement.models import Vendor
from apps.warranty.models import Warranty, WarrantyDocument
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_tracking_conversion_invflows import convert, world
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_accepted_request, make_box, make_issued_request
from tests.test_admin_direct_loans import direct_payload, direct_url
from tests.test_qr_asset_move_core import _asset_qr, _move_payload, _move_response, _move_setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]
S = InventoryAsset.Status


def check(response, status, code=None):
    assert (response.status_code, response.data.get("code")) == (status, code), response.data


def post(client, name, pk, body=None, **headers):
    return client.post(reverse(name, args=[pk]), body or {}, format="json", **headers)


def generate(client, product, count, **fields):
    key = fields.pop("key", None)
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key is not None else {}
    return post(client, "asset-generate", product.pk, {"count": count, **fields}, **headers)


def individual_world(count=1, **fields):
    space, actor, client, product = world(False, total_quantity=count, available_quantity=count, **fields)
    check(convert(client, product, "individual"), 200)
    product.refresh_from_db()
    return space, actor, client, product


def rebind(client, qr, target, kind="asset"):
    return post(client, "qr-rebind-target", qr.pk, {"target_type": kind, "target_id": target.pk})


def assert_qr_target(qr, target):
    qr.refresh_from_db()
    assert (qr.target_type, qr.target_id, qr.status) == ("asset", target.pk, QrCode.Status.ACTIVE)


@pytest.mark.parametrize("status", [S.AVAILABLE, S.DAMAGED, S.MAINTENANCE, S.LOST])
def test_t04_retires_exactly_one_unit_revokes_its_qr_and_frees_quota(status):
    space, actor, client, product = individual_world(count=2)
    unit, remaining = product.assets.order_by("pk")
    qr, remaining_qr = _asset_qr(unit, actor), _asset_qr(remaining, actor)
    if status != S.AVAILABLE:
        with transaction.atomic():
            unit = InventoryAsset.objects.select_for_update().get(pk=unit.pk)
            availability.move_asset_status(unit, status)
    assert asset_usage(space) == 2

    response = post(client, "admin-inventory-asset-retire", unit.pk)
    check(response, 200)
    assert response.data["status"] == S.RETIRED
    assert response.data["qr_code_id"] is None
    product.refresh_from_db()
    qr.refresh_from_db()
    assert (product.total_quantity, product.available_quantity) == (1, 1)
    assert qr.status == QrCode.Status.REVOKED
    assert_qr_target(remaining_qr, remaining)
    assert asset_usage(space) == 1
    entry = AuditLog.objects.get(action="inventory.asset_retired", target_id=str(unit.pk))
    assert entry.meta["previous_status"] == status
    check(post(client, "admin-inventory-asset-retire", unit.pk), 409, "asset_retired")


@pytest.mark.parametrize("status", [S.RESERVED, S.ISSUED])
def test_t04_retire_refuses_unavailable_units(status):
    _, actor, client, product = individual_world()
    unit = product.assets.get()
    qr = _asset_qr(unit, actor)
    InventoryAsset.objects.filter(pk=unit.pk).update(status=status)
    check(post(client, "admin-inventory-asset-retire", unit.pk), 409, "asset_in_use")
    unit.refresh_from_db()
    assert unit.status == status
    assert_qr_target(qr, unit)


def test_t04_retire_refuses_last_available_unit_held_by_a_reservation():
    space, actor, client, product = individual_world()
    unit = product.assets.get()
    qr = _asset_qr(unit, actor)
    with transaction.atomic():
        availability.reserve_for_request(make_accepted_request(space, product, 1))
    check(post(client, "admin-inventory-asset-retire", unit.pk), 409, "unit_reserved")
    product.refresh_from_db()
    assert (product.total_quantity, product.reserved_quantity, product.available_quantity) == (1, 1, 0)
    assert_qr_target(qr, unit)


def test_t04_retire_refuses_quantity_tracking_and_requires_edit_inventory():
    space, _, client, product = world(False)
    unit = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Historical")
    check(post(client, "admin-inventory-asset-retire", unit.pk), 400, "individual_tracking_required")
    counter = staff_account(space, "fx-c-counter", "handover")
    check(post(client_for(counter, space, False), "admin-inventory-asset-retire", unit.pk), 403, "permission_denied")
    unit.refresh_from_db()
    assert unit.status == S.AVAILABLE


def test_inv04_retired_units_refused_by_all_label_assignment_routes():
    space, actor, client, product = individual_world()
    unit = product.assets.get()
    qr = _asset_qr(unit, actor)
    check(post(client, "admin-inventory-asset-retire", unit.pk), 200)
    fields = {"makerspace_id": space.pk, "asset_id": unit.pk}
    check(post(client, "asset-qr", unit.pk), 400, "asset_retired")
    check(client.post(reverse("qr-tools"), fields, format="json"), 400, "asset_retired")
    check(client.post(reverse("qr-external-assign"), {**fields, "value": "retired-label"}, format="json"),
          400, "asset_retired")
    batch = QrPrintBatch.objects.create(makerspace=space, title="Batch")
    response = client.post(
        f"/api/v1/admin/qr-print-batches/{batch.pk}/items", {"qr_code_id": qr.pk, "label_text": "Unit"}, format="json",
    )
    check(response, 400, "asset_retired")
    assert not batch.items.exists()
    assert not QrCode.objects.filter(target_type="asset", target_id=unit.pk, status="active").exists()


def test_t08_and_t23_round_trip_ignores_retired_units_and_labels_only_new_live_units():
    space, _, client, product = individual_world(count=3)
    box = make_box(space)
    product.box = box
    product.save(update_fields=["box"])
    product.assets.update(box=box)
    old_ids = set(product.assets.values_list("pk", flat=True))
    check(generate(client, product, 3), 201)
    check(convert(client, product, "quantity"), 200)
    assert asset_usage(space) == 0
    assert not report_assets(space.pk).exists()
    contents_url = reverse("container-contents", args=[box.pk])
    contents = client.get(contents_url)
    check(contents, 200)
    assert contents.data["assets"] == []

    check(convert(client, product, "individual"), 200)
    response = generate(client, product, 3)
    check(response, 201)
    new_ids = set(product.assets.exclude(pk__in=old_ids).values_list("pk", flat=True))
    assert {row["id"] for row in response.data["assets"]} == new_ids
    assert set(QrCode.objects.filter(makerspace=space, target_type="asset", status="active")
               .values_list("target_id", flat=True)) == new_ids
    product.refresh_from_db()
    assert product.total_quantity == asset_usage(space) == len(new_ids) == 3
    assert set(report_assets(space.pk).values_list("pk", flat=True)) == new_ids
    assert {row["id"] for row in client.get(contents_url).data["assets"]} == new_ids


def test_t05_add_units_creates_exactly_the_requested_count_without_labelling_existing_units():
    space, _, client, product = individual_world(count=3)
    existing = set(product.assets.values_list("pk", flat=True))
    response = generate(client, product, 2, add_units=True, key="add-two", serial_numbers=["s1", "s2"])
    check(response, 201)
    new_units = product.assets.exclude(pk__in=existing)
    assert set(new_units.values_list("pk", flat=True)) == {row["id"] for row in response.data["assets"]}
    assert set(new_units.values_list("serial_number", flat=True)) == {"s1", "s2"}
    assert not QrCode.objects.filter(makerspace=space, target_type="asset", target_id__in=existing).exists()
    product.refresh_from_db()
    assert (product.total_quantity, product.available_quantity, asset_usage(space)) == (5, 5, 5)
    no_qr_role = staff_account(space, "fx-c-no-qr", "handover")
    check(generate(client_for(no_qr_role, space, False), product, 2, add_units=True, key="denied"),
          403, "permission_denied")


@pytest.mark.parametrize("add_units", [False, True])
def test_p09_retry_replays_original_units_qrs_and_print_batch(add_units):
    space, _, client, product = individual_world(count=0)
    fields = {"key": "one-attempt", "add_units": add_units, "create_print_batch": True}
    original = generate(client, product, 3, **fields)
    replay = generate(client, product, 3, **fields)
    check(original, 201)
    check(replay, 201)
    assert replay.json() == original.json()
    check(generate(client, product, 2, **fields), 409, "idempotency_key_reused")
    product.refresh_from_db()
    assert (product.total_quantity, product.assets.count()) == (3, 3)
    assert QrPrintBatch.objects.get(makerspace=space).items.count() == 3
    assert QrCode.objects.filter(makerspace=space, target_type="asset").count() == 3
    assert AuditLog.objects.filter(makerspace=space, action="asset_units.generated").count() == 1


def test_p09_explicit_add_units_requires_a_valid_key():
    _, _, client, product = individual_world(count=0)
    check(generate(client, product, 2, add_units=True), 400, "idempotency_key_required")
    check(generate(client, product, 2, add_units=True, key="bad key"), 400, "invalid_idempotency_key")
    assert not product.assets.exists()


@pytest.mark.allow_unadmitted_write(reason="The test itself revokes the role inside the request.")
def test_t06_conversion_rechecks_authority_after_the_view_admits_the_actor(monkeypatch):
    space, actor, client, product = world(False)
    original = tracking_conversion.require_module_locked

    def revoke_before_lock(space_id, module):
        MakerspaceMembership.staff_tracks.filter(makerspace=space, user=actor).update(status="revoked")
        assert not rbac.can(actor, rbac.Action.EDIT_INVENTORY, space.pk)
        return original(space_id, module)

    monkeypatch.setattr(tracking_conversion, "require_module_locked", revoke_before_lock)
    check(convert(client, product, "individual"), 403, "permission_denied")
    product.refresh_from_db()
    assert product.tracking_mode == "quantity"
    assert not product.assets.exists()
    assert not AuditLog.objects.filter(makerspace=space, action="inventory.tracking_converted").exists()


def test_t06_conversion_locks_qr_then_unit_then_product():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    _, _, client, product = individual_world()
    check(generate(client, product, 1), 201)
    tables = {model._meta.db_table for model in (QrCode, InventoryAsset, type(product))}
    locked = []

    def capture_lock(execute, sql, params, many, context):
        if " FOR UPDATE" in sql and ' FROM "' in sql:
            table = sql.split(' FROM "', 1)[1].split('"', 1)[0]
            if table in tables and table not in locked:
                locked.append(table)
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture_lock):
        check(convert(client, product, "quantity"), 200)
    assert locked == [model._meta.db_table for model in (QrCode, InventoryAsset, type(product))]


@pytest.mark.parametrize(("status", "code", "http_status"), [
    (S.RETIRED, "asset_retired", 400),
    (S.LOST, "asset_unavailable", 409),
    (S.ISSUED, "asset_unavailable", 409),
    (S.RESERVED, "asset_unavailable", 409),
])
@pytest.mark.parametrize("busy_side", ["source", "target"])
def test_t07_rebind_refuses_unavailable_units(busy_side, status, code, http_status):
    _, actor, client, product = individual_world(count=2)
    source, target = product.assets.order_by("pk")
    qr = _asset_qr(source, actor)
    InventoryAsset.objects.filter(pk=(source if busy_side == "source" else target).pk).update(status=status)
    check(rebind(client, qr, target), http_status, code)
    assert_qr_target(qr, source)


@pytest.mark.parametrize("busy_side", ["source", "target"])
def test_t07_rebind_refuses_open_reviewed_request_even_if_the_unit_looks_available(busy_side):
    space, actor, client, product = individual_world(count=2)
    source, target = product.assets.order_by("pk")
    qr = _asset_qr(source, actor)
    request = make_issued_request(space, actor, [(product, 1)])
    HardwareRequestItemAsset.objects.create(
        request_item=request.items.get(), asset=source if busy_side == "source" else target,
    )
    check(rebind(client, qr, target), 409, "asset_on_reviewed_request")
    assert_qr_target(qr, source)


def test_t07_rebind_checks_public_loan_membership_and_product_state():
    space, actor, client, product = individual_world(count=2)
    source, target = product.assets.order_by("pk")
    qr = _asset_qr(source, actor)
    check(rebind(client, qr, product, kind="product"), 400, "target_product_individual")
    product.is_archived = True
    product.save(update_fields=["is_archived"])
    check(rebind(client, qr, target), 409, "target_product_archived")
    product.is_archived = False
    product.save(update_fields=["is_archived"])
    request = make_issued_request(space, actor, [(product, 1)])
    loan = PublicToolLoan.objects.create(
        makerspace=space, request=request, requester=request.requester, source=PublicToolLoan.Source.ADMIN_DIRECT,
        target_type="direct", target_id=request.pk, target_label=target.asset_tag, asset_ids=[target.pk],
    )
    check(rebind(client, qr, target), 409, "asset_on_loan")
    check(post(client, "admin-inventory-asset-retire", target.pk), 409, "asset_in_use")
    assert_qr_target(qr, source)
    loan.status = PublicToolLoan.Status.RETURNED
    loan.save(update_fields=["status"])
    check(rebind(client, qr, target), 200)
    assert_qr_target(qr, target)


def test_t22_direct_handout_keeps_its_unit_issued_on_fix_conversion_and_retire():
    space, actor, client, product = individual_world()
    unit = product.assets.get()
    qr = _asset_qr(unit, actor)
    manager = staff_account(space, "fx-c-desk-manager", "space_manager")
    desk = client_for(manager, space, False)
    check(desk.post(direct_url(space), direct_payload(makerspace=space, qr_payloads=[qr.payload]), format="json"), 201)
    check(post(client, "admin-inventory-asset-fix-status", unit.pk, {"action": "shelve"}),
          400, "invalid_asset_status")
    conversion = convert(client, product, "quantity")
    check(conversion, 409, "conversion_blocked")
    assert {item["code"] for item in conversion.data["blockers"]} >= {"issued"}
    check(post(client, "admin-inventory-asset-retire", unit.pk), 409, "asset_in_use")
    unit.refresh_from_db()
    assert unit.status == S.ISSUED
    assert_qr_target(qr, unit)


def test_req20_fix_shelf_checks_the_locked_asset_when_the_initial_read_is_stale(monkeypatch):
    _, _, client, product = individual_world()
    unit = product.assets.get()
    with transaction.atomic():
        availability.move_asset_status(InventoryAsset.objects.select_for_update().get(pk=unit.pk), S.ISSUED)
    original = QuerySet.get

    def get_with_stale_initial_status(queryset, *args, **kwargs):
        row = original(queryset, *args, **kwargs)
        if isinstance(row, InventoryAsset) and row.pk == unit.pk and not queryset.query.select_for_update:
            row.status = S.AVAILABLE
        return row

    with monkeypatch.context() as patch:
        patch.setattr(QuerySet, "get", get_with_stale_initial_status)
        check(post(client, "admin-inventory-asset-fix-status", unit.pk, {"action": "shelve"}),
              400, "invalid_asset_status")
    unit.refresh_from_db()
    product.refresh_from_db()
    assert unit.status == S.ISSUED
    assert (product.issued_quantity, product.needs_fix_quantity) == (1, 0)


@pytest.mark.parametrize("has_warranty", [True, False])
def test_t24_asset_move_transfers_warranty_and_bill_and_records_warranty_id(has_warranty):
    source, destination, actor, _, asset, qr = _move_setup("fx-c-warranty")
    if has_warranty:
        vendor = Vendor.objects.create(makerspace=source, name="Source vendor")
        warranty = Warranty.objects.create(makerspace=source, asset=asset, vendor=vendor)
        bill = WarrantyDocument.objects.create(
            warranty=warranty, object_key=f"warranty/{source.pk}/invoice.pdf", original_filename="invoice.pdf",
            content_type="application/pdf", size_bytes=42,
        )
    check(_move_response(actor, qr, _move_payload(asset, destination)), 200)
    entry = AuditLog.objects.get(action="inventory.asset_moved_makerspace", target_id=str(asset.pk))
    if not has_warranty:
        assert "warranty_id" not in entry.meta
        return
    warranty.refresh_from_db()
    warranty.clean()
    assert warranty.makerspace_id == destination.pk and warranty.vendor_id is None
    assert not WarrantyDocument.objects.filter(warranty__makerspace=source, pk=bill.pk).exists()
    assert WarrantyDocument.objects.get(warranty__makerspace=destination, pk=bill.pk).object_key == bill.object_key
    assert entry.meta["warranty_id"] == warranty.pk
