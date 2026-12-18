"""INV-FLOWS (decisions 1091, 1092): the quantity <-> individual conversion and every path that used to
change a tracking mode, or leave stock without units, as a side effect."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode, QrScanEvent
from apps.hardware_requests.models import LoanWaitlistEntry
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.shop.models import ShopProduct, ShopVariant
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_accepted_request, make_member, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]
NATIVE = [False, True]


def world(native, slug="invflows", **product):
    space = live_space(slug, MODULE_KEYS)
    actor = staff_account(space, f"{slug}-manager", "inventory_manager")
    client = client_for(actor, space, native)
    defaults = dict(name="Drill", total_quantity=4, available_quantity=4)
    row = make_product(space, **{**defaults, **product})
    return space, actor, client, row


def convert(client, product, target):
    return client.post(reverse("admin-inventory-convert-tracking", args=[product.pk]), {"target": target}, format="json")


def codes(response):
    return {row["code"] for row in response.data["blockers"]}


def units(product, *statuses):
    rows = InventoryAsset.objects.filter(product=product)
    return rows.filter(status__in=statuses) if statuses else rows


# --- The field report: where "quantity -> individual" broke ------------------------------------------


@pytest.mark.parametrize("native", NATIVE)
def test_plain_patch_of_tracking_mode_is_refused_and_points_at_the_action(native):
    _, _, client, product = world(native)
    response = client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"tracking_mode": "individual"}, format="json")
    assert response.status_code == 409 and response.data["code"] == "use_conversion_action"
    product.refresh_from_db()
    assert product.tracking_mode == "quantity" and not units(product).exists()
    same = client.patch(reverse("admin-inventory-detail", args=[product.pk]),
                        {"tracking_mode": "quantity", "name": "Drill 2"}, format="json")
    assert same.status_code == 200  # the edit form always sends the current mode back; that stays allowed


def test_root_cause_individual_with_stock_but_no_units_cannot_be_borrowed():
    """The state the old PATCH/create/procurement paths produced: counted and listed, but never issuable."""
    space = live_space("invflows-root", MODULE_KEYS)
    product = make_product(space, tracking_mode="individual", total_quantity=5, available_quantity=5)
    assert product.available_quantity == 5
    with pytest.raises(availability.InsufficientStock):
        availability.assert_individual_assets_available(product, 1)


@pytest.mark.parametrize("native", NATIVE)
def test_unit_qr_generation_never_flips_a_quantity_item(native):
    _, _, client, product = world(native, total_quantity=10, available_quantity=6, issued_quantity=4)
    response = client.post(reverse("asset-generate", args=[product.pk]), {"count": 2}, format="json")
    assert response.status_code == 409 and response.data["code"] == "convert_first"
    product.refresh_from_db()
    assert (product.tracking_mode, product.total_quantity, product.available_quantity, product.issued_quantity) == (
        "quantity", 10, 6, 4)  # the old flip rebuilt every bucket from two units and erased the 4 on loan
    assert not units(product).exists()


@pytest.mark.parametrize("native", NATIVE)
def test_create_individual_with_starting_stock_creates_the_units(native):
    space, _, client, _ = world(native)
    url = reverse("admin-inventory", args=[space.pk])
    body = {"name": "Laptop", "tracking_mode": "individual", "total_quantity": 3, "available_quantity": 3}
    response = client.post(url, body, format="json")
    assert response.status_code == 201, response.data
    product = InventoryProduct.objects.get(pk=response.data["id"])
    assert units(product, "available").count() == 3 and (product.total_quantity, product.available_quantity) == (3, 3)
    bad = client.post(url, {**body, "name": "Laptop 2", "available_quantity": 1}, format="json")
    assert bad.status_code == 400


@pytest.mark.parametrize("native", NATIVE)
def test_adjust_quantity_refuses_individual_items(native):
    _, _, client, product = world(native, tracking_mode="individual", total_quantity=0, available_quantity=0)
    response = client.post(reverse("admin-inventory-adjust-quantity", args=[product.pk]),
                           {"delta_available": 2, "reason": "found"}, format="json")
    assert response.status_code == 409 and response.data["code"] == "individual_stock_is_unit_owned"
    product.refresh_from_db()
    assert product.available_quantity == 0


# --- Conversion: quantity -> individual --------------------------------------------------------------


@pytest.mark.parametrize("native", NATIVE)
def test_quantity_to_individual_creates_exactly_total_units_and_audits(native):
    _, actor, client, product = world(native)
    response = convert(client, product, "individual")
    assert response.status_code == 200 and response.data["tracking_mode"] == "individual"
    product.refresh_from_db()
    assert units(product, "available").count() == units(product).count() == 4
    assert (product.total_quantity, product.available_quantity) == (4, 4)
    entry = AuditLog.objects.filter(action="inventory.tracking_converted", target_id=str(product.pk)).get()
    assert entry.meta["units_created"] == 4 and entry.meta["to"] == "individual"
    # and the item is borrowable again: the units exist for issue/self-checkout to link
    availability.assert_individual_assets_available(product, 4)


def test_quantity_to_individual_with_zero_stock_makes_zero_units():
    _, _, client, product = world(False, total_quantity=0, available_quantity=0)
    assert convert(client, product, "individual").status_code == 200
    assert not units(product).exists()


@pytest.mark.parametrize("bucket", ["reserved", "issued", "damaged", "lost", "needs_fix"])
def test_quantity_to_individual_is_refused_for_every_unavailable_bucket(bucket):
    _, _, client, product = world(False, total_quantity=4, available_quantity=3, **{f"{bucket}_quantity": 1})
    response = convert(client, product, "individual")
    assert response.status_code == 409 and response.data["code"] == "conversion_blocked"
    assert codes(response) == {bucket}
    product.refresh_from_db()
    assert product.tracking_mode == "quantity" and not units(product).exists()


def test_quantity_to_individual_is_refused_for_consumables():
    _, _, client, product = world(False, is_consumable=True)
    response = convert(client, product, "individual")
    assert response.status_code == 409 and codes(response) == {"consumable"}


def test_quantity_to_individual_is_refused_inside_open_flows():
    space, actor, client, product = world(False)
    make_accepted_request(space, product, 1)
    LoanWaitlistEntry.objects.create(makerspace=space, product=product, user=make_member("waiter", space), quantity=1)
    session = StocktakeSession.objects.create(makerspace=space, started_by=actor)
    StocktakeLine.objects.create(stocktake=session, product=product, expected_quantity=4, counted_quantity=4)
    listing = ShopProduct.objects.create(makerspace=space, name="Listing", slug="listing")
    ShopVariant.objects.create(makerspace=space, product=listing, name="Linked", price=0, linked_product=product)
    response = convert(client, product, "individual")
    assert response.status_code == 409
    assert codes(response) == {"open_request", "waitlist", "open_stocktake", "shop_listing"}
    assert all(row["detail"] for row in response.data["blockers"])
    product.refresh_from_db()
    assert product.tracking_mode == "quantity"


def test_converting_to_the_current_mode_is_a_typed_conflict():
    _, _, client, product = world(False)
    response = convert(client, product, "quantity")
    assert response.status_code == 409 and response.data["code"] == "already_target_mode"


# --- Conversion: individual -> quantity --------------------------------------------------------------


def individual_world(native, count=3):
    space, actor, client, product = world(native, tracking_mode="individual", total_quantity=0, available_quantity=0)
    for index in range(count):
        InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"U-{index}")
    availability.reconcile_individual_product_from_assets(product)
    return space, actor, client, product


@pytest.mark.parametrize("native", NATIVE)
def test_individual_to_quantity_retires_units_revokes_qr_and_keeps_history(native):
    space, actor, client, product = individual_world(native)
    unit = units(product).first()
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=unit.pk, created_by=actor)
    QrScanEvent.objects.create(makerspace=space, qr_code=qr, actor=actor, context=QrScanEvent.Context.REASSIGNMENT)
    response = convert(client, product, "quantity")
    assert response.status_code == 200, response.data
    product.refresh_from_db()
    assert (product.tracking_mode, product.total_quantity, product.available_quantity) == ("quantity", 3, 3)
    assert units(product, "retired").count() == units(product).count() == 3  # rows kept, never deleted
    qr.refresh_from_db()
    assert qr.status == "revoked" and QrScanEvent.objects.filter(qr_code=qr).count() == 1
    assert client.get(reverse("admin-inventory-lending-history", args=[product.pk])).status_code == 200
    entry = AuditLog.objects.filter(action="inventory.tracking_converted", target_id=str(product.pk)).get()
    assert entry.meta["units_retired"] == 3


def test_individual_to_quantity_is_refused_unless_every_unit_is_on_the_shelf():
    _, _, client, product = individual_world(False)
    unit = units(product).first()
    unit.status = InventoryAsset.Status.ISSUED
    unit.save()
    availability.reconcile_individual_product_from_assets(product)
    response = convert(client, product, "quantity")
    assert response.status_code == 409 and codes(response) == {"issued"}
    unit.status = InventoryAsset.Status.MAINTENANCE
    unit.save()
    availability.reconcile_individual_product_from_assets(product)
    assert codes(convert(client, product, "quantity")) == {"needs_fix"}
    product.refresh_from_db()
    assert product.tracking_mode == "individual" and units(product, "retired").count() == 0


def test_individual_with_stock_but_no_units_converts_back_keeping_its_counts():
    """Recovery for items an old PATCH left individual: the buckets are the only record, so they are kept."""
    _, _, client, product = world(False, tracking_mode="individual", total_quantity=5, available_quantity=5)
    assert convert(client, product, "quantity").status_code == 200
    product.refresh_from_db()
    assert (product.tracking_mode, product.total_quantity, product.available_quantity) == ("quantity", 5, 5)


def test_round_trip_never_reuses_a_retired_unit_tag():
    _, _, client, product = world(False)
    for target in ("individual", "quantity", "individual"):
        assert convert(client, product, target).status_code == 200
    product.refresh_from_db()
    assert units(product, "available").count() == 4 and units(product, "retired").count() == 4
    assert len(set(units(product).values_list("asset_tag", flat=True))) == 8


def test_preview_reports_units_and_blockers_without_writing():
    _, _, client, product = world(False, total_quantity=4, available_quantity=3, issued_quantity=1)
    response = client.get(reverse("admin-inventory-convert-tracking", args=[product.pk]))
    assert response.status_code == 200
    assert (response.data["target"], response.data["units_to_create"], response.data["allowed"]) == ("individual", 4, False)
    assert {row["code"] for row in response.data["blockers"]} == {"issued"}
    assert not units(product).exists()


# --- Other paths that touched tracking mode or stock without units -----------------------------------


def test_bulk_import_never_changes_an_existing_items_mode_and_creates_units_for_new_individual_rows():
    from apps.admin_api.bulk_import_apply import apply_import
    space, actor, _, product = world(False, name="Existing")
    rows = [{"n": "Existing", "t": "individual", "q": 4, "a": 4}, {"n": "Fresh", "t": "individual", "q": 2, "a": 2}]
    mapping = {"name": "n", "tracking_mode": "t", "total_quantity": "q", "available_quantity": "a"}
    result = apply_import(actor, space, rows, mapping, allow_partial=True)
    product.refresh_from_db()
    assert product.tracking_mode == "quantity" and not units(product).exists()
    assert result["errors"]
    fresh = InventoryProduct.objects.get(makerspace=space, name="Fresh")
    assert units(fresh, "available").count() == 2 and fresh.total_quantity == 2
