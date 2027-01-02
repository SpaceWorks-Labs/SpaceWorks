"""GAP-LEND2 (decisions 1150/1169): convert-tracking on an archived item, container edit/move x Box states.

Every case asserts the exact status, the exact audit action and that no bucket, request, child or unit moved.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box
from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import InventoryAsset, InventoryProduct
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_tracking_conversion_invflows import convert, units, world
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_accepted_request, make_box, make_issued_request, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_containers]
BUCKETS = ("total_quantity", "available_quantity", "reserved_quantity", "issued_quantity", "damaged_quantity",
           "lost_quantity", "needs_fix_quantity")


def buckets(product):
    product.refresh_from_db()
    return tuple(getattr(product, name) for name in BUCKETS)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_an_archived_item_converts_both_ways_audited_and_stays_archived(native):
    _, _, client, product = world(native, slug="gl2-arch-conv", is_archived=True)
    before = buckets(product)
    to_individual = convert(client, product, "individual")
    assert to_individual.status_code == 200 and to_individual.data["tracking_mode"] == "individual"
    product.refresh_from_db()
    assert product.is_archived is True
    assert units(product, "available").count() == units(product).count() == 4
    assert buckets(product) == before
    back = convert(client, product, "quantity")
    assert back.status_code == 200 and back.data["tracking_mode"] == "quantity"
    product.refresh_from_db()
    assert product.is_archived is True and units(product, "retired").count() == 4
    assert buckets(product) == before
    entries = AuditLog.objects.filter(action="inventory.tracking_converted", target_id=str(product.pk)).order_by("pk")
    assert [(e.meta["from"], e.meta["to"]) for e in entries] == [("quantity", "individual"), ("individual", "quantity")]


def test_an_archived_item_still_refuses_a_blocked_or_pointless_conversion_with_the_exact_code():
    _, _, client, product = world(False, slug="gl2-arch-block", is_archived=True, total_quantity=4,
                                  available_quantity=3, issued_quantity=1)
    blocked = convert(client, product, "individual")
    assert (blocked.status_code, blocked.data["code"]) == (409, "conversion_blocked")
    same = convert(client, product, "quantity")
    assert (same.status_code, same.data["code"]) == (409, "already_target_mode")
    product.refresh_from_db()
    assert product.tracking_mode == "quantity" and not units(product).exists()
    assert not AuditLog.objects.filter(action="inventory.tracking_converted").exists()


# ---------------------------------------------------------------- containers


def container_world(slug, native=False):
    space = live_space(slug, MODULE_KEYS)
    actor = staff_account(space, f"{slug}-mgr", "inventory_manager")
    return space, client_for(actor, space, native)


def make_state(space, state):
    """A Box in each state of the guard's Box vocabulary, with what the state implies."""
    box = make_box(space, label=f"Shelf {state}")
    request = product = child = None
    if state == "holds_items":
        product = make_product(space, name="Held item", box=box)
        child = Box.objects.create(makerspace=space, label="Child shelf", parent=box)
    elif state == "linked_to_open_request":
        product = make_product(space, name="Linked item", box=box)
        request = make_accepted_request(space, product, 1)
        HardwareRequest.objects.filter(pk=request.pk).update(assigned_box=box)
    elif state == "archived":
        Box.objects.filter(pk=box.pk).update(is_active=False)
    box.refresh_from_db()
    return box, product, request, child


def fingerprint(product, request, child):
    return (buckets(product) if product else None,
            (HardwareRequest.objects.filter(pk=request.pk).values_list("status", "assigned_box_id").get()
             if request else None),
            (Box.objects.filter(pk=child.pk).values_list("parent_id", "is_active").get() if child else None))


STATES = ["empty", "holds_items", "linked_to_open_request", "archived"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("state", STATES)
def test_a_container_field_edit_is_allowed_in_every_state_and_touches_nothing_it_holds(state, native):
    space, client = container_world(f"gl2-cpatch-{state}"[:40], native)
    box, product, request, child = make_state(space, state)
    held = fingerprint(product, request, child)
    audits = AuditLog.objects.count()
    response = client.patch(reverse("container-detail", args=[box.pk]),
                            {"label": "Renamed shelf", "location": "Rack 4", "description": "Edited"}, format="json")
    assert response.status_code == 200, response.data
    box.refresh_from_db()
    assert (box.label, box.location, box.description) == ("Renamed shelf", "Rack 4", "Edited")
    assert box.is_active is (state != "archived")
    assert fingerprint(product, request, child) == held
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["container.updated"]


@pytest.mark.parametrize("state", ["empty", "holds_items", "linked_to_open_request"])
def test_a_container_can_be_archived_and_an_archived_one_restored_without_touching_what_it_holds(state):
    space, client = container_world(f"gl2-carch-{state}"[:40])
    box, product, request, child = make_state(space, state)
    held = fingerprint(product, request, child)
    url = reverse("container-detail", args=[box.pk])
    assert client.patch(url, {"is_active": False}, format="json").status_code == 200
    box.refresh_from_db()
    assert box.is_active is False and fingerprint(product, request, child) == held
    assert client.patch(url, {"is_active": True}, format="json").status_code == 200
    box.refresh_from_db()
    assert box.is_active is True and fingerprint(product, request, child) == held


def test_deactivating_a_box_does_not_block_returning_the_loan_that_holds_it():
    space, client = container_world("gl2-carch-issued")
    manager = staff_account(space, "gl2-carch-issued-ret", "inventory_manager")
    product = make_product(space, name="Out item")
    loan = make_issued_request(space, manager, [(product, 1)])
    box = loan.assigned_box
    assert client.patch(reverse("container-detail", args=[box.pk]), {"is_active": False}, format="json").status_code == 200
    loan.refresh_from_db()
    assert (loan.status, loan.assigned_box_id) == ("issued", box.pk)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("state", ["linked_to_open_request", "archived"])
def test_moving_a_container_in_these_states_re_parents_it_and_changes_nothing_else(state, native):
    space, client = container_world(f"gl2-cmove-{state}"[:40], native)
    box, product, request, child = make_state(space, state)
    parent = make_box(space, label="New parent")
    held = fingerprint(product, request, child)
    audits = AuditLog.objects.count()
    response = client.post(reverse("container-move", args=[box.pk]), {"parent_id": parent.pk}, format="json")
    assert response.status_code == 200, response.data
    box.refresh_from_db()
    assert (box.parent_id, box.is_active) == (parent.pk, state != "archived")
    assert fingerprint(product, request, child) == held
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["container.moved"]
    # and out again: a null parent detaches it
    assert client.post(reverse("container-move", args=[box.pk]), {"parent_id": None}, format="json").status_code == 200
    box.refresh_from_db()
    assert box.parent_id is None
    assert InventoryAsset.objects.filter(makerspace=space).count() == 0
    assert InventoryProduct.objects.filter(makerspace=space).count() == (1 if product else 0)
