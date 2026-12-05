"""FLOW-GUARD (decision 1123): product PATCH x every object state x edit kind, through real HTTP.

One product per state, one edit per row. Expectations are the decided contracts: bucket fields are never
writable through PATCH (400), the tracking mode only moves through the conversion action (409
``use_conversion_action``), archiving a product that is still in use is a typed 409 naming blockers, and a
rename/visibility/restore edit never touches a quantity bucket in any state. A foreign space's manager gets 404.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.hardware_requests.models import HardwareRequest
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_tracking_conversion_invflows import world
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_accepted_request, make_issued_request

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
BUCKETS = ("total_quantity", "available_quantity", "reserved_quantity", "issued_quantity",
           "damaged_quantity", "lost_quantity", "needs_fix_quantity")

STATES = ("in_stock", "reserved", "issued", "partially_returned", "damaged", "lost", "needs_fix", "archived",
          "individual_no_units", "consumable", "hidden_from_public", "has_open_requests")
ARCHIVE_BLOCKED = {"reserved", "issued", "partially_returned", "has_open_requests"}
ARCHIVE_OK = {"in_stock", "damaged", "archived"}


def build(state):
    """(space, actor, client, product) with the product in ``state``."""
    fields = {
        "reserved": dict(available_quantity=3, reserved_quantity=1),
        "damaged": dict(available_quantity=3, damaged_quantity=1),
        "lost": dict(available_quantity=3, lost_quantity=1),
        "needs_fix": dict(available_quantity=3, needs_fix_quantity=1),
        "archived": dict(is_archived=True),
        "individual_no_units": dict(tracking_mode="individual", total_quantity=0, available_quantity=0),
        "consumable": dict(is_consumable=True),
        "hidden_from_public": dict(is_public=False),
    }.get(state, {})
    space, actor, client, product = world(False, slug=f"fg-{state}"[:40].replace("_", "-"), **fields)
    if state in {"issued", "partially_returned"}:
        request = make_issued_request(space, actor, [(product, 2)])
        if state == "partially_returned":
            request.status = HardwareRequest.Status.PARTIALLY_RETURNED
            request.save(update_fields=["status"])
    if state == "has_open_requests":
        make_accepted_request(space, product, 1)
    product.refresh_from_db()
    return space, actor, client, product


def snapshot(product):
    row = InventoryProduct.objects.get(pk=product.pk)
    return {name: getattr(row, name) for name in BUCKETS}


def patch(client, product, body):
    return client.patch(reverse("admin-inventory-detail", args=[product.pk]), body, format="json")


@pytest.mark.parametrize("state", STATES)
def test_a_rename_succeeds_in_every_state_audits_and_never_moves_a_bucket(state):
    _, _, client, product = build(state)
    before = snapshot(product)
    response = patch(client, product, {"name": f"Renamed in {state}"})
    assert response.status_code == 200, (state, response.status_code, response.data)
    assert InventoryProduct.objects.get(pk=product.pk).name == f"Renamed in {state}"
    assert snapshot(product) == before
    assert AuditLog.objects.filter(action="inventory.updated", target_id=str(product.pk)).exists()


@pytest.mark.parametrize("state", STATES)
def test_public_visibility_can_be_flipped_in_every_state(state):
    _, _, client, product = build(state)
    flipped = not product.is_public
    response = patch(client, product, {"is_public": flipped})
    assert response.status_code == 200, (state, response.status_code, response.data)
    assert InventoryProduct.objects.get(pk=product.pk).is_public is flipped


@pytest.mark.parametrize("state", STATES)
def test_a_bucket_field_in_a_patch_is_refused_in_every_state_and_nothing_changes(state):
    _, _, client, product = build(state)
    before = snapshot(product)
    response = patch(client, product, {"available_quantity": before["available_quantity"] + 5})
    assert response.status_code == 400, (state, response.status_code)
    assert snapshot(product) == before


@pytest.mark.parametrize("state", STATES)
def test_the_tracking_mode_cannot_be_flipped_by_patch_in_any_state(state):
    _, _, client, product = build(state)
    other = "quantity" if product.tracking_mode == "individual" else "individual"
    before = snapshot(product)
    response = patch(client, product, {"tracking_mode": other})
    assert response.status_code == 409 and response.data["code"] == "use_conversion_action", (state, response.data)
    row = InventoryProduct.objects.get(pk=product.pk)
    assert row.tracking_mode == product.tracking_mode and snapshot(product) == before


@pytest.mark.parametrize("state", STATES)
def test_archiving_follows_what_still_uses_the_item(state):
    _, _, client, product = build(state)
    response = patch(client, product, {"is_archived": True})
    row = InventoryProduct.objects.get(pk=product.pk)
    if state in ARCHIVE_BLOCKED:
        assert response.status_code == 409 and response.data["code"] == "archive_blocked", (state, response.status_code)
        assert response.data["blockers"], "a refused archive must name its blockers"
        assert row.is_archived is False
    elif state in ARCHIVE_OK:
        assert response.status_code == 200, (state, response.status_code, response.data)
        assert row.is_archived is True
    else:  # lost / needs_fix / individual_no_units / consumable / hidden: no blocker, so exactly 200 (decision 1145)
        assert response.status_code == 200, (state, response.status_code)
        assert row.is_archived is True


@pytest.mark.parametrize("state", STATES)
def test_restoring_is_safe_in_every_state_and_only_an_archived_item_changes(state):
    _, _, client, product = build(state)
    before = snapshot(product)
    response = patch(client, product, {"is_archived": False})
    assert response.status_code == 200, (state, response.status_code, response.data)
    assert InventoryProduct.objects.get(pk=product.pk).is_archived is False
    assert snapshot(product) == before


@pytest.mark.parametrize("state", STATES)
def test_a_manager_of_another_space_gets_the_same_404_in_every_state_and_changes_nothing(state):
    _, _, _, product = build(state)
    foreign = live_space(f"fg-foreign-{state}"[:40].replace("_", "-"), MODULE_KEYS)
    outsider = staff_account(foreign, f"fg-out-{state}"[:40], "inventory_manager")
    response = patch(client_for(outsider, foreign, False), product, {"name": "Hijacked"})
    assert response.status_code == 404, (state, response.status_code)
    assert InventoryProduct.objects.get(pk=product.pk).name != "Hijacked"


@pytest.mark.parametrize("state", STATES)
def test_a_member_without_edit_authority_is_refused_in_every_state(state):
    space, _, _, product = build(state)
    member = staff_account(space, f"fg-member-{state}"[:40], "member")
    response = patch(client_for(member, space, False), product, {"name": "Nope"})
    assert response.status_code == 404, (state, response.status_code)  # decisions 733/1145: a member has no staff standing
    assert InventoryProduct.objects.get(pk=product.pk).name != "Nope"
