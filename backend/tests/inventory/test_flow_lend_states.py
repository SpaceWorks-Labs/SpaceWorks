"""FLOW-LEND (decision 1139): quantity-moving routes x every InventoryProduct state, through real HTTP/services.

Item states come from the FLOW-GUARD builder (one product per state). The invariant under test: a route that is not
about reserved/issued stock never moves reserved/issued/needs-fix buckets, and a route refused for a state changes nothing.
"""
import pytest
from django.urls import reverse

from apps.inventory.models import InventoryAsset, InventoryProduct
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_product_edit_states_flowguard import BUCKETS, STATES, build, snapshot
from tests.return_helpers import authenticated_client, make_product, make_space
from tests.test_admin_direct_loans import direct_payload, direct_url, eligible_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_lending]
HELD = ("reserved_quantity", "issued_quantity", "needs_fix_quantity")


@pytest.mark.parametrize("state", STATES)
def test_unit_generation_creates_units_only_for_an_individual_item_and_never_touches_a_quantity_item(state):
    _, _, client, product = build(state)
    before = snapshot(product)
    response = client.post(reverse("asset-generate", args=[product.pk]), {"count": 3}, format="json")
    if state == "individual_no_units":
        assert response.status_code == 201, response.content
        after = snapshot(product)
        assert (after["total_quantity"], after["available_quantity"]) == (3, 3)
        assert InventoryAsset.objects.filter(product=product).count() == 3
        return
    assert response.status_code == 409 and response.data["code"] == "convert_first", response.content
    assert snapshot(product) == before
    assert not InventoryAsset.objects.filter(product=product).exists()


@pytest.mark.parametrize("state", STATES)
def test_quantity_adjustment_never_moves_held_buckets_and_never_goes_negative_in_any_state(state):
    _, _, client, product = build(state)
    before = snapshot(product)
    url = reverse("admin-inventory-adjust-quantity", args=[product.pk])
    up = client.post(url, {"delta_available": 1, "reason": "found one"}, format="json")
    if state == "individual_no_units":
        assert up.status_code == 409 and up.data["code"] == "individual_stock_is_unit_owned"
        assert snapshot(product) == before
        return
    after_up = snapshot(product)
    assert all(after_up[f] == before[f] for f in HELD), (state, before, after_up)
    if up.status_code == 200:
        assert after_up["available_quantity"] == before["available_quantity"] + 1
    assert after_up["total_quantity"] == sum(after_up[f] for f in BUCKETS if f != "total_quantity")
    down = client.post(url, {"delta_available": -(after_up["available_quantity"] + 5), "reason": "overdraw"}, format="json")
    assert (down.status_code, down.json()) == (400, ["Quantity adjustment cannot make a bucket negative."]), down.content
    assert snapshot(product) == after_up


@pytest.mark.parametrize("state", STATES)
def test_a_re_import_updates_descriptive_fields_but_never_the_stock_buckets_in_any_state(state):
    from apps.admin_api.bulk_import_apply import apply_import
    space, actor, _, product = build(state)
    before = snapshot(product)
    mapping = {"name": "n", "total_quantity": "q", "available_quantity": "a", "description": "d"}
    apply_import(actor, space, [{"n": product.name, "q": 99, "a": 99, "d": "re-imported"}], mapping, allow_partial=True)
    assert snapshot(product) == before  # the sheet cannot rewrite reserved/issued/damaged/lost stock
    row = InventoryProduct.objects.get(pk=product.pk)
    assert row.is_archived == (state == "archived") and row.is_consumable == (state == "consumable")


# state -> (product fields, direct handout allowed?)
DIRECT = {
    "in_stock": ({}, True),
    "reserved": (dict(total_quantity=4, available_quantity=3, reserved_quantity=1), True),
    "issued": (dict(total_quantity=4, available_quantity=2, issued_quantity=2), True),
    "damaged": (dict(total_quantity=4, available_quantity=3, damaged_quantity=1), True),
    "lost": (dict(total_quantity=4, available_quantity=3, lost_quantity=1), True),
    "needs_fix": (dict(total_quantity=4, available_quantity=3, needs_fix_quantity=1), True),
    "hidden_from_public": (dict(is_public=False), True),
    "archived": (dict(is_archived=True), False),
    "consumable": (dict(is_consumable=True), False),
    "individual_no_units": (dict(tracking_mode="individual", total_quantity=0, available_quantity=0), False),
    "all_stock_reserved": (dict(total_quantity=2, available_quantity=0, reserved_quantity=2), False),
}


@pytest.mark.parametrize("state", list(DIRECT))
def test_a_direct_handout_takes_only_available_stock_of_a_lendable_item(state):
    fields, allowed = DIRECT[state]
    space = make_space(f"flend-dl-{state}".replace("_", "-"))
    product = make_product(space, **fields)
    staff = staff_account(space, f"flend-dl-staff-{state}".replace("_", "-"), "space_manager")
    before = snapshot(product)
    response = authenticated_client(staff).post(
        direct_url(space),
        direct_payload(makerspace=space, borrower=eligible_member(space), items=[{"product_id": product.pk, "quantity": 1}]),
        format="json")
    after = snapshot(product)
    if allowed:
        assert response.status_code == 201, response.content
        assert after["available_quantity"] == before["available_quantity"] - 1
        assert after["issued_quantity"] == before["issued_quantity"] + 1
        assert (after["reserved_quantity"], after["damaged_quantity"], after["lost_quantity"], after["needs_fix_quantity"]) == (
            before["reserved_quantity"], before["damaged_quantity"], before["lost_quantity"], before["needs_fix_quantity"])
        return
    code = "tool_unavailable" if state == "all_stock_reserved" else "validation_error"
    assert (response.status_code, response.json()["code"]) == (400, code), response.content
    assert after == before


def test_a_re_import_leaves_absent_columns_alone_and_only_a_present_empty_cell_clears():
    from apps.admin_api.bulk_import_apply import apply_import
    from tests.inventory.test_tracking_conversion_invflows import world
    from tests.return_helpers import make_box
    space, actor, _, product = world(False, slug="flend-reimport")
    box = make_box(space)
    InventoryProduct.objects.filter(pk=product.pk).update(
        box=box, is_public=False, public_self_checkout_enabled=True, show_public_count=True,
        public_availability_mode="hidden", image_key=f"items/{space.id}/keep.png")
    base = {"name": "n", "total_quantity": "q", "available_quantity": "a", "description": "d"}
    apply_import(actor, space, [{"n": product.name, "q": 4, "a": 4, "d": "second pass"}], base)
    row = InventoryProduct.objects.get(pk=product.pk)
    assert (row.description, row.box_id, row.is_public, row.public_self_checkout_enabled, row.show_public_count,
            row.public_availability_mode, row.image_key) == ("second pass", box.pk, False, True, True, "hidden",
                                                             f"items/{space.id}/keep.png")
    apply_import(actor, space, [{"n": product.name, "q": 4, "a": 4, "b": ""}], {**base, "box_code": "b", "description": None})
    assert InventoryProduct.objects.get(pk=product.pk).box_id is None  # a PRESENT column with an empty cell clears it
