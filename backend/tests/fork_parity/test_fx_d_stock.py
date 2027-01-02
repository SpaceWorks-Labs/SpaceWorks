"""Fork parity for stock admission, stocktakes and transfers."""
import random

import pytest
from django.db import transaction
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.audit import services as audit
from apps.hardware_requests.models import PublicToolLoan
from apps.inventory import availability
from apps.inventory.models import Category, InventoryAsset, InventoryProduct
from apps.inventory.public_availability import get_public_availability
from apps.operations.models import InventoryAdjustment, StocktakeLedgerEntry, StocktakePolicy, StockTransfer
from apps.procurement import services as procurement
from tests.fixed_roles.helpers import assign_builtin_roles, staff_account
from tests.modules.test_switch_matrix_objects_rest_support import switch
from tests.return_helpers import authenticated_client, make_accepted_request, make_box, make_issued_request, make_product, make_space, make_user
from tests.test_procurement_move_to_inventory import create_payload, received_item

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]


@pytest.fixture
def world():
    space = make_space("fx-d-stock")
    actor = staff_account(space, "fx-d-manager", "space_manager")
    return space, actor, authenticated_client(actor)


def post(client, route, pk, body=None):
    return client.post(reverse(route, args=[pk]), body or {}, format="json")


def outcome(response, status, code=None):
    assert (response.status_code, response.data.get("code")) == (status, code), response.data


def field_error(response, field, code):
    assert response.status_code == 400, response.data
    detail = response.data[field]
    assert (detail[0] if isinstance(detail, list) else detail).code == code


def item_row(name, **fields):
    return {"name": name, "total_quantity": 2, "available_quantity": 2, **fields}


def transfer_body(product, **fields):
    return {"reason": "Stock move", "lines": [{"product_id": product.pk, "quantity": 2}], **fields}


def platform_client():
    return authenticated_client(make_user("fx-d-platform", User.Role.SUPERADMIN, access_status="active"))


@pytest.mark.parametrize("field", ["total_quantity", "available_quantity"])
def test_t03_single_initial_count_sets_both_buckets(world, field):
    space, _, client = world
    result = post(client, "admin-inventory", space.pk, {"name": "Meter", field: 4})
    outcome(result, 201)
    assert (result.data["total_quantity"], result.data["available_quantity"]) == (4, 4)


@pytest.mark.parametrize("counts", [{"total_quantity": 10, "available_quantity": 4}, {"needs_fix_quantity": 2}])
def test_t03_admin_create_refuses_phantom_stock(world, counts):
    space, _, client = world
    response = post(client, "admin-inventory", space.pk, {"name": "Meter", **counts})
    outcome(response, 400, "invalid_initial_stock")
    assert isinstance(response.data["detail"], str)
    assert not InventoryProduct.objects.filter(makerspace=space).exists()


@pytest.mark.parametrize("field", ["issued_quantity", "reserved_quantity"])
def test_t03_admin_create_refuses_loan_owned_buckets(world, field):
    space, _, client = world
    response = post(client, "admin-inventory", space.pk, {"name": "Meter", field: 2})
    outcome(response, 400, "invalid_initial_stock")
    assert isinstance(response.data["detail"], str)
    assert [entry.code for entry in response.data[field]] == ["invalid"]
    assert not InventoryProduct.objects.filter(makerspace=space).exists()


@pytest.mark.parametrize("fields", [{"issued_quantity": 2}, {"available_quantity": 1}, {"needs_fix_quantity": 1}])
def test_t03_import_flags_invalid_initial_counts_in_preview_and_apply(world, fields):
    space, _, client = world
    body = {"rows": [item_row("Parts", **fields)]}
    preview = post(client, "inventory-import-preview", space.pk, body)
    outcome(preview, 200)
    assert [(row["row"], row["code"]) for row in preview.data["errors"]] == [(2, "invalid_initial_stock")]
    result = post(client, "inventory-import-apply", space.pk, body)
    outcome(result, 400, "invalid_initial_stock")
    assert result.data["applied"] is False
    assert not InventoryProduct.objects.filter(makerspace=space).exists()


def test_t03_ambiguous_names_skip_one_row_and_warn_for_archived_and_repeated_names(world):
    space, _, client = world
    make_product(space, "Drill")
    make_product(space, "Drill")
    archived = make_product(space, "Archive", is_archived=True)
    body = {"rows": [item_row("Drill"), item_row("Clamps"), item_row("Clamps"), item_row("Archive")]}
    preview = post(client, "inventory-import-preview", space.pk, body)
    outcome(preview, 200)
    assert [(row["row"], row["code"]) for row in preview.data["errors"]] == [(2, "ambiguous_item_name")]
    warnings = {entry["row"]: entry["warnings"] for entry in preview.data["warnings"]}
    assert all("name" in warnings[row] for row in (3, 4))
    assert "total_quantity" in warnings[4]
    assert [row["action"] for row in preview.data["rows"]] == ["error", "create", "update", "update"]
    assert set(warnings[5]) == {"is_archived", "total_quantity"}
    applied = post(client, "inventory-import-apply", space.pk, body)
    outcome(applied, 200)
    assert (applied.data["applied"], applied.data["partial"], applied.data["created"], applied.data["updated"]) == (True, True, 1, 2)
    clamps = InventoryProduct.objects.get(makerspace=space, name="Clamps")
    archived.refresh_from_db()
    assert (clamps.total_quantity, clamps.available_quantity, archived.total_quantity, archived.is_archived) == (2, 2, 10, True)


@pytest.mark.parametrize("match", ["slug", "name"])
@pytest.mark.parametrize("individual", [False, True])
def test_t09_cross_transfer_resolves_a_destination_local_category(world, match, individual):
    space, _, _client = world
    destination = make_space("fx-d-category-dest")
    source_category = Category.objects.create(makerspace=space, name="MCU", slug="mcu")
    destination_category = Category.objects.create(
        makerspace=destination, name="MCU" if match == "name" else "Controllers",
        slug="mcu" if match == "slug" else "controllers",
    )
    source = make_product(space, "ESP32", category=source_category)
    target = make_product(destination, "ESP32", category=destination_category,
                          tracking_mode="individual" if individual else "quantity")
    client = platform_client()
    for _ in range(2):
        result = post(client, "stock-transfers", space.pk, transfer_body(source, destination_makerspace_id=destination.pk))
        if individual:
            field_error(result, "product_id", "invalid")
        else:
            outcome(result, 201)
    source.refresh_from_db()
    target.refresh_from_db()
    assert InventoryProduct.objects.filter(makerspace=destination).count() == 1
    assert (source.available_quantity, target.available_quantity) == ((10, 10) if individual else (6, 14))


def test_transfer_retry_returns_original_receipt_and_audits_once(world):
    space, _, client = world
    destination = make_box(space)
    product = make_product(space)
    body = transfer_body(product, destination_container_id=destination.pk, idempotency_key="request-1")
    first = post(client, "stock-transfers", space.pk, body)
    outcome(first, 201)
    replay = post(client, "stock-transfers", space.pk, body)
    outcome(replay, 201)
    assert replay.data == first.data
    outcome(post(client, "stock-transfers", space.pk, {**body, "reason": "Different"}), 409, "idempotency_key_reused")
    assert StockTransfer.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="stock_transfer.applied").count() == 1
    product.refresh_from_db()
    assert product.available_quantity == 8


@pytest.mark.parametrize("qty,code", [(1_000_001, "max_value"), (-1_000_001, "min_value"), (2**31, "max_value")])
def test_t10_adjust_delta_is_bounded_on_api_and_control_form(world, qty, code):
    from apps.inventory.admin_forms import InventoryQuantityAdjustmentForm

    space, _, client = world
    product = make_product(space)
    body = {"delta_available": qty, "delta_damaged": 0, "delta_lost": 0, "reason": "Count"}
    field_error(post(client, "admin-inventory-adjust-quantity", product.pk, body), "delta_available", code)
    form = InventoryQuantityAdjustmentForm(body)
    assert not form.is_valid()
    assert form.errors.as_data()["delta_available"][0].code == code
    assert not InventoryAdjustment.objects.filter(product=product).exists()


@pytest.mark.parametrize("route,body,action", [
    ("admin-inventory-adjust-quantity", {"delta_available": -2, "reason": "Count"}, "inventory.quantity_adjusted"),
    ("admin-needs-fix-action", {"action": "shelve", "quantity": 2}, "inventory.needs_fix_shelve"),
])
def test_t10_t11_retry_with_stale_expected_counts_does_not_apply_twice(world, route, body, action):
    space, _, client = world
    product = make_product(space)
    body = {**body, "expected_available": 10, "expected_needs_fix": 0}
    outcome(post(client, route, product.pk, body), 200)
    outcome(post(client, route, product.pk, body), 409, "stale_count")
    product.refresh_from_db()
    assert product.available_quantity == 8
    assert AuditLog.objects.filter(makerspace=space, action=action, target_id=str(product.pk)).count() == 1


def test_t12_staff_low_stock_matches_rounded_public_limited_band(world):
    space, _, client = world
    limited = make_product(space, "Limited", total_quantity=7, available_quantity=2, damaged_quantity=5)
    empty = make_product(space, "Empty", total_quantity=7, available_quantity=0, damaged_quantity=7)
    assert get_public_availability(limited)["label"] == "Limited"
    assert get_public_availability(empty)["label"] == "Unavailable"
    listing = client.get(reverse("admin-inventory", args=[space.pk]), {"low_stock": "true"})
    outcome(listing, 200)
    assert [row["id"] for row in listing.data["results"]] == [limited.pk]


def test_t13_fix_shelf_includes_the_archived_flag(world):
    space, _, client = world
    product = make_product(space, "Archived", is_archived=True, available_quantity=9, needs_fix_quantity=1)
    result = client.get(reverse("admin-needs-fix-shelf"), {"makerspace": space.pk})
    outcome(result, 200)
    assert [(row["id"], row["is_archived"]) for row in result.data["results"]] == [(product.pk, True)]


@pytest.mark.parametrize("status,to_status,code", [
    ("issued", None, "asset_on_loan"), ("reserved", None, "asset_on_loan"),
    ("available", "lost", "invalid_transfer_status"), ("available", None, "asset_on_loan"),
])
def test_t14_transfer_refuses_busy_units_even_when_the_request_only_relocates_them(world, status, to_status, code):
    space, actor, client = world
    source, destination = make_box(space), make_box(space)
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, box=source, status=status, asset_tag="FX-D-1")
    if status == "available" and to_status is None:
        request = make_issued_request(space, actor, [(product, 1)])
        PublicToolLoan.objects.create(makerspace=space, request=request, requester=request.requester,
                                      target_type="asset", target_id=asset.pk, target_label="FX-D-1", asset_ids=[asset.pk])
    line = {"asset_id": asset.pk, **({"to_status": to_status} if to_status else {})}
    result = post(client, "stock-transfers", space.pk, {"reason": "Relocate", "destination_container_id": destination.pk, "lines": [line]})
    outcome(result, 400, code)
    asset.refresh_from_db()
    assert asset.box_id == source.pk
    assert not StockTransfer.objects.filter(makerspace=space).exists()


def test_t15_apply_skips_an_issued_count_line_and_applies_the_next_line(world):
    space, actor, client = world
    issued, fresh = make_product(space, "Issued"), make_product(space, "Fresh")
    session = post(client, "stocktakes", space.pk)
    outcome(session, 201)
    session_id = session.data["id"]
    lines = [post(client, "stocktake-count-lines", session_id, {"product_id": item.pk, "counted_quantity": 8}) for item in (issued, fresh)]
    for line in lines:
        outcome(line, 201)
    outcome(post(client, "stocktake-complete", session_id), 200)
    outcome(post(client, "stocktake-approve", session_id), 200)
    make_issued_request(space, actor, [(issued, 1)])
    applied = post(client, "stocktake-apply-adjustments", session_id)
    outcome(applied, 200)
    assert applied.data["status"] == "applied"
    assert [(line["line_id"], line["code"]) for line in applied.data["skipped_lines"]] == [(lines[0].data["id"], "stale_count")]
    assert list(StocktakeLedgerEntry.objects.filter(stocktake_id=session_id).values_list("product_id", "delta")) == [(fresh.pk, -2)]
    audit_row = AuditLog.objects.get(action="stocktake.adjustments_applied", target_id=str(session_id))
    assert audit_row.meta["skipped_lines"] == applied.data["skipped_lines"]


def test_t15_savepoint_rolls_back_ledger_entries_when_held_stock_cannot_be_adjusted(world):
    space, _, client = world
    held, fresh = make_product(space, "Held"), make_product(space, "Fresh")
    opened = post(client, "stocktakes", space.pk)
    outcome(opened, 201)
    pk = opened.data["id"]
    held_line = post(client, "stocktake-count-lines", pk, {"product_id": held.pk, "counted_quantity": 8})
    outcome(held_line, 201)
    outcome(post(client, "stocktake-count-lines", pk, {"product_id": fresh.pk, "counted_quantity": 8}), 201)
    outcome(post(client, "stocktake-complete", pk), 200)
    outcome(post(client, "stocktake-approve", pk), 200)
    request = make_accepted_request(space, held, quantity=10)
    with transaction.atomic():
        availability.reserve_for_request(request)
    result = post(client, "stocktake-apply-adjustments", pk)
    outcome(result, 200)
    assert [(entry["line_id"], entry["code"]) for entry in result.data["skipped_lines"]] == [(held_line.data["id"], "stock_unavailable")]
    assert list(StocktakeLedgerEntry.objects.filter(stocktake_id=pk).values_list("product_id", "delta")) == [(fresh.pk, -2)]
    held.refresh_from_db()
    assert (held.available_quantity, held.reserved_quantity) == (0, 10)


@pytest.mark.parametrize("disciplined", [False, True])
def test_t16_only_space_manager_can_self_approve_an_undisciplined_count(world, disciplined):
    space, actor, client = world
    if disciplined:
        space.enabled_features = sorted(set(space.enabled_features) | {"stocktake.discipline"})
        space.save(update_fields=["enabled_features"])
        StocktakePolicy.objects.create(makerspace=space, variance_threshold=0)
    counter = authenticated_client(staff_account(space, "fx-d-counter", "inventory_manager"))
    item = make_product(space)
    opened = post(client, "stocktakes", space.pk)
    outcome(opened, 201)
    assert opened.data["variance_threshold"] == (0 if disciplined else None)
    pk = opened.data["id"]
    outcome(post(client, "stocktake-count-lines", pk, {"product_id": item.pk, "counted_quantity": 8}), 201)
    outcome(post(client, "stocktake-complete", pk), 200)
    outcome(post(counter, "stocktake-approve", pk), 403, "permission_denied")
    approved = post(client, "stocktake-approve", pk)
    if disciplined:
        assert (approved.status_code, [entry.code for entry in approved.data]) == (400, ["invalid"])
        reviewer = staff_account(space, "fx-d-reviewer", "space_manager")
        reviewed = post(authenticated_client(reviewer), "stocktake-approve", pk)
        outcome(reviewed, 200)
        assert reviewed.data["approved_by"] == reviewer.pk
        return
    outcome(approved, 200)
    assert approved.data["approved_by"] == actor.pk
    outcome(post(counter, "stocktake-apply-adjustments", pk), 403, "permission_denied")
    outcome(post(client, "stocktake-apply-adjustments", pk), 200)


def test_t17_cross_transfer_requires_platform_authority_and_respects_held_stock(world):
    space, actor, client = world
    destination = make_space("fx-d-authority-dest")
    assign_builtin_roles(actor, destination, "space_manager")
    source = make_product(space, available_quantity=1, reserved_quantity=9)
    body = transfer_body(source, destination_makerspace_id=destination.pk)
    outcome(post(client, "stock-transfers", space.pk, body), 403, "permission_denied")
    authorized = platform_client()
    field_error(post(authorized, "stock-transfers", space.pk, body), "quantity", "invalid")
    source.refresh_from_db()
    assert (source.available_quantity, source.reserved_quantity) == (1, 9)
    assert not InventoryProduct.objects.filter(makerspace=destination).exists()
    allowed = {**body, "lines": [{"product_id": source.pk, "quantity": 1}], "idempotency_key": "reserved-move"}
    first = post(authorized, "stock-transfers", space.pk, allowed)
    outcome(first, 201)
    replay = post(authorized, "stock-transfers", space.pk, allowed)
    outcome(replay, 201)
    assert replay.data["id"] == first.data["id"]
    assert InventoryProduct.objects.get(makerspace=destination).available_quantity == 1


def test_t18_asset_unit_creation_is_gated_in_api_import_and_procurement(world):
    space, _, client = world
    switch(space, "asset_units")
    outcome(post(client, "admin-inventory", space.pk, {"name": "Unit item", "tracking_mode": "individual"}), 400, "module_disabled")
    body = {"rows": [item_row("Imported unit item", tracking_mode="individual")]}
    preview = post(client, "inventory-import-preview", space.pk, body)
    outcome(preview, 200)
    assert [row["code"] for row in preview.data["errors"]] == ["module_disabled"]
    outcome(post(client, "inventory-import-apply", space.pk, body), 400, "module_disabled")
    receipt = received_item(space)
    outcome(post(client, "procurement:to-buy-move-to-inventory", receipt.pk,
                 create_payload(tracking_mode="individual")), 400, "module_disabled")
    receipt.refresh_from_db()
    assert receipt.moved_to_inventory_at is None
    assert not InventoryProduct.objects.filter(makerspace=space).exists()


def test_t19_seeded_sequence_conserves_each_bucket_and_uses_expected_counts(world):
    space, _, client = world
    product = make_product(space, available_quantity=8, needs_fix_quantity=2)
    rng = random.Random(19)
    available, shelf = 8, 2
    deltas, shelf_moves = [], []
    for _ in range(24):
        choices = ["adjust"] + (["shelve"] if available else []) + (["repair", "scrap"] if shelf else [])
        action = rng.choice(choices)
        expected = {"expected_available": available, "expected_needs_fix": shelf}
        if action == "adjust":
            delta = rng.choice([1, 2] + ([-1] if available else []))
            outcome(post(client, "admin-inventory-adjust-quantity", product.pk, {
                **expected, "delta_available": delta, "reason": "Cycle count",
            }), 200)
            available += delta
            deltas.append(delta)
        else:
            body = {**expected, "action": action, "quantity": 1}
            outcome(post(client, "admin-needs-fix-action", product.pk, body), 200)
            outcome(post(client, "admin-needs-fix-action", product.pk, body), 409, "stale_count")
            available += {"shelve": -1, "repair": 1, "scrap": 0}[action]
            shelf += 1 if action == "shelve" else -1
            shelf_moves.append(f"inventory.needs_fix_{action}")
        product.refresh_from_db()
        assert (product.available_quantity, product.needs_fix_quantity, product.total_quantity) == (available, shelf, available + shelf)
    assert list(InventoryAdjustment.objects.filter(product=product).order_by("pk").values_list("delta_available", flat=True)) == deltas
    assert list(AuditLog.objects.filter(makerspace=space, action__startswith="inventory.needs_fix_").order_by("pk").values_list("action", flat=True)) == shelf_moves


@pytest.mark.parametrize("action", ["inventory.created", "inventory.updated"])
def test_t20_create_and_archive_rollback_if_their_audit_write_fails(world, action, monkeypatch):
    space, _, client = world
    product = make_product(space, name="Existing")
    record = audit.record

    def fail_target(actor, name, **kwargs):
        if name == action:
            raise RuntimeError("audit unavailable")
        return record(actor, name, **kwargs)

    monkeypatch.setattr(audit, "record", fail_target)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        if action == "inventory.created":
            post(client, "admin-inventory", space.pk, {"name": "New item", "total_quantity": 2, "tracking_mode": "individual"})
        else:
            client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"is_archived": True}, format="json")
    assert not InventoryProduct.objects.filter(makerspace=space, name="New item").exists()
    assert not InventoryAsset.objects.filter(makerspace=space).exists()
    product.refresh_from_db()
    assert product.is_archived is False


def test_t21_archiving_the_last_broken_unit_removes_the_empty_item_from_dashboard(world):
    space, _, client = world
    product = make_product(space, tracking_mode="individual", available_quantity=1, total_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="FX-D-last")
    outcome(post(client, "admin-inventory-asset-fix-status", asset.pk, {"action": "shelve"}), 200)
    dashboard = f"/api/v1/admin/makerspace/{space.pk}/dashboard"
    before = client.get(dashboard)
    outcome(before, 200)
    assert before.data["low_stock"] == 1
    outcome(client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"is_archived": True}, format="json"), 200)
    after = client.get(dashboard)
    outcome(after, 200)
    assert after.data["low_stock"] == 0


def test_t25_cross_transfer_requires_transfers_in_the_other_space(world):
    space, _, _client = world
    destination = make_space("fx-d-destination-off")
    modules = switch(destination, "stock_transfers")
    source = make_product(space)
    client = platform_client()
    body = transfer_body(source, destination_makerspace_id=destination.pk, idempotency_key="off-state-retry")
    result = post(client, "stock-transfers", space.pk, body)
    outcome(result, 404, "module_disabled")
    assert result.data["module"] == "stock_transfers"
    source.refresh_from_db()
    assert source.available_quantity == 10
    assert not StockTransfer.objects.filter(makerspace=space).exists()
    switch(destination, "stock_transfers", original=modules)
    first = post(client, "stock-transfers", space.pk, body)
    outcome(first, 201)
    replay = post(client, "stock-transfers", space.pk, body)
    outcome(replay, 201)
    assert replay.data["id"] == first.data["id"]
    assert StockTransfer.objects.filter(makerspace=space).count() == 1


def test_procurement_count_and_conversion_limits_refuse_before_stock_writes(world):
    space, actor, client = world
    receipt = received_item(space)
    field_error(post(client, "procurement:to-buy-move-to-inventory", receipt.pk,
                     create_payload(quantity=1_000_001)), "quantity", "max_value")
    with pytest.raises(ValidationError) as refused:
        procurement.move_to_inventory(actor, receipt, mode="create", quantity=1_000_001,
                                      is_public=False, public_availability_mode="hidden", show_public_count=False,
                                      public_self_checkout_enabled=False)
    assert (refused.value.status_code, str(refused.value.detail["code"])) == (400, "quantity_out_of_range")
    oversized = make_product(space, total_quantity=501, available_quantity=501)
    outcome(post(client, "admin-inventory-convert-tracking", oversized.pk, {"target": "individual"}), 400, "conversion_unit_limit")
    oversized.refresh_from_db()
    assert oversized.tracking_mode == "quantity"
    assert not oversized.assets.exists()


def test_unarchive_only_counts_live_units_against_the_quota(world, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, client = world
    space.resource_limit_overrides = {"assets": 1}
    space.save(update_fields=["resource_limit_overrides"])
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1, is_archived=True)
    for tag, status in (("Live", "available"), ("Retired", "retired")):
        InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=tag, status=status)
    outcome(client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"is_archived": False}, format="json"), 200)
    assert InventoryAsset.objects.filter(product=product).count() == 2
