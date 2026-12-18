"""FLOW-LEND (decision 1120): quantity/unit moves while stock is reserved, issued or held by a loan."""
from threading import Barrier

import pytest
from django.db import close_old_connections, connection, connections
from django.urls import reverse

from apps.boxes.models import Box, QrCode
from apps.hardware_requests import self_checkout_helpers, workflow
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, InventoryProduct
from tests.inventory.test_reservations import member, space_with, submit
from tests.inventory.test_tracking_conversion_invflows import world
from tests.return_helpers import make_accepted_request, make_member, make_product
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]


def individual_world(slug, units=3, **extra):
    space, actor, client, product = world(False, slug=slug, tracking_mode="individual", total_quantity=units,
                                          available_quantity=units, **extra)
    rows = [InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"{slug}-{n}") for n in range(units)]
    return space, client, product, rows


def buckets(product):
    row = InventoryProduct.objects.get(pk=product.pk)
    return (row.available_quantity, row.reserved_quantity, row.issued_quantity, row.needs_fix_quantity, row.total_quantity)


def test_shelving_a_unit_keeps_the_hold_of_an_accepted_request_and_refuses_the_last_held_unit():
    space, client, product, units = individual_world("flend-hold", units=3)
    request = make_accepted_request(space, product, 2)
    from django.db import transaction
    with transaction.atomic():
        availability.reserve_for_request(request)
    assert buckets(product) == (1, 2, 0, 0, 3)
    shelve = lambda unit: client.post(reverse("admin-inventory-asset-fix-status", args=[unit.pk]), {"action": "shelve"}, format="json")
    assert shelve(units[0]).status_code == 200  # the one spare unit may go to the fix shelf
    assert buckets(product) == (0, 2, 0, 1, 3)  # the reservation survived the unit move (reconcile used to erase it)
    refused = shelve(units[1])
    assert refused.status_code == 409 and refused.data["code"] == "unit_reserved"
    assert buckets(product) == (0, 2, 0, 1, 3)


@pytest.mark.parametrize("action,field", [("shelve", "available_quantity"), ("repair", "needs_fix_quantity"), ("scrap", "needs_fix_quantity")])
def test_count_based_fix_shelf_actions_refuse_an_individually_tracked_item(action, field):
    space, client, product, _ = individual_world(f"flend-fix-{action}", units=2)
    InventoryProduct.objects.filter(pk=product.pk).update(needs_fix_quantity=1, available_quantity=1)
    before = buckets(product)
    response = client.post(reverse("admin-needs-fix-action", args=[product.pk]), {"action": action, "quantity": 1}, format="json")
    assert response.status_code == 409 and response.data["code"] == "individual_stock_is_unit_owned"
    assert buckets(product) == before


def test_count_based_fix_shelf_still_works_for_a_quantity_item():
    _, _, client, product = world(False, slug="flend-fix-qty")
    response = client.post(reverse("admin-needs-fix-action", args=[product.pk]), {"action": "shelve", "quantity": 1}, format="json")
    assert response.status_code == 200
    assert buckets(product) == (3, 0, 0, 1, 4)


def test_a_box_checkout_never_lends_a_consumable_inside_it():
    space = space_with("flend-box")
    box = Box.objects.create(makerspace=space, label="Kit box")
    tool = make_product(space, name="Saw", box=box, public_self_checkout_enabled=True, total_quantity=2, available_quantity=2)
    glue = make_product(space, name="Glue", box=box, public_self_checkout_enabled=True, is_consumable=True,
                        total_quantity=5, available_quantity=5)
    qr = QrCode.objects.create(makerspace=space, target_type="box", target_id=box.pk)
    from django.db import transaction
    with transaction.atomic(), pytest.raises(RequestValidationError) as denied:
        self_checkout_helpers._checkout_target(qr)
    assert denied.value.code == "box_contents_ineligible"
    assert buckets(tool) == (2, 0, 0, 0, 2)
    assert buckets(glue) == (5, 0, 0, 0, 5)


def test_procurement_topup_into_an_archived_item_is_refused():
    from apps.procurement.models import ToBuyItem
    from apps.procurement import services
    space = space_with("flend-topup")
    actor = make_member("flend-topup-actor", space)
    archived = make_product(space, is_archived=True, total_quantity=1, available_quantity=1)
    item = ToBuyItem.objects.create(makerspace=space, kind=ToBuyItem.Kind.HARDWARE, name="x", quantity=2,
                                    status=ToBuyItem.Status.RECEIVED)
    from rest_framework.exceptions import ValidationError
    with pytest.raises(ValidationError):
        services.move_to_inventory(actor, item, mode="topup", product_id=archived.pk, quantity=2, is_public=False,
                                   public_availability_mode="status_only", show_public_count=False,
                                   public_self_checkout_enabled=False)
    assert buckets(archived) == (1, 0, 0, 0, 1)


@pytest.mark.django_db(transaction=True)
def test_accepting_the_last_unit_races_a_self_checkout_of_it_and_exactly_one_wins():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    space = space_with("flend-race")
    staff = make_member("flend-race-staff", space)
    product = make_product(space, public_self_checkout_enabled=True, available_quantity=1, total_quantity=1)
    pending = submit(space, member(space, "flend-race-r"), product)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    gate = Barrier(2)

    def run(job):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            gate.wait(timeout=15)
            try:
                return ("ok", job())
            except Exception as exc:
                return ("err", exc)
        finally:
            connections.close_all()

    def checkout():
        from django.db import transaction
        with transaction.atomic():
            return self_checkout_helpers._checkout_target(qr)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [f.result(timeout=60) for f in [pool.submit(run, lambda: workflow.accept_request(staff, pending)),
                                                  pool.submit(run, checkout)]]
    assert sorted(kind for kind, _ in results) == ["err", "ok"]
    row = InventoryProduct.objects.get(pk=product.pk)
    assert row.available_quantity == 0 and row.reserved_quantity + row.issued_quantity == 1


def test_a_missing_problem_report_marks_an_individual_unit_lost_like_the_quantity_path():
    from tests.return_helpers import authenticated_client, make_space
    from tests.test_problem_report_triage import _payload, _returned_report, _triage_url
    space = make_space("flend-missing")
    manager = make_member("flend-missing-mgr", space)
    product = make_product(space, total_quantity=1, available_quantity=1, tracking_mode="individual")
    unit = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="M1")
    report, item = _returned_report(space, product, asset_ids=[unit.id])
    response = authenticated_client(manager).post(_triage_url(space, report), _payload("missing", item), format="json")
    assert response.status_code == 200
    unit.refresh_from_db()
    assert unit.status == InventoryAsset.Status.LOST
    assert InventoryProduct.objects.get(pk=product.pk).lost_quantity == 1


def test_fix_shelf_count_action_roles_and_tenancy():
    """A handover-only role is refused (403); a manager of another space gets the identical 404 as for a missing id."""
    from tests.handout_roles import make_handout_member
    from tests.return_helpers import authenticated_client, make_space
    space, _, client, product = world(False, slug="flend-roles")
    url = reverse("admin-needs-fix-action", args=[product.pk])
    body = {"action": "shelve", "quantity": 1}
    assert authenticated_client(make_handout_member("flend-handout", space)).post(url, body, format="json").status_code == 403
    other = make_space("flend-roles-other")
    foreign = authenticated_client(make_member("flend-foreign-mgr", other))
    missing = foreign.post(reverse("admin-needs-fix-action", args=[product.pk + 9999]), body, format="json")
    assert foreign.post(url, body, format="json").status_code == missing.status_code == 404
    assert buckets(product) == (4, 0, 0, 0, 4)


@pytest.mark.parametrize("status,expected", [("damaged", 200), ("lost", 400), ("retired", 400)])
def test_unit_fix_shelf_accepts_only_available_or_damaged_units(status, expected):
    space, client, product, units = individual_world(f"flend-unit-{status}", units=2)
    InventoryAsset.objects.filter(pk=units[0].pk).update(status=status)
    InventoryProduct.objects.filter(pk=product.pk).update(available_quantity=1)
    if status == "damaged":
        InventoryProduct.objects.filter(pk=product.pk).update(damaged_quantity=1)
    response = client.post(reverse("admin-inventory-asset-fix-status", args=[units[0].pk]), {"action": "shelve"}, format="json")
    assert response.status_code == expected


def test_procurement_topup_of_an_individual_item_creates_units_not_a_bare_bucket_credit():
    from apps.procurement import services
    from apps.procurement.models import ToBuyItem
    space, _, _, product = world(False, slug="flend-topup-ind", tracking_mode="individual", total_quantity=1, available_quantity=1)
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="T0")
    actor = make_member("flend-topup-ind-actor", space)
    item = ToBuyItem.objects.create(makerspace=space, kind=ToBuyItem.Kind.HARDWARE, name="x", quantity=2,
                                    status=ToBuyItem.Status.RECEIVED)
    services.move_to_inventory(actor, item, mode="topup", product_id=product.pk, quantity=2, is_public=False,
                               public_availability_mode="status_only", show_public_count=False,
                               public_self_checkout_enabled=False)
    assert InventoryAsset.objects.filter(product=product).count() == 3
    assert buckets(product) == (3, 0, 0, 0, 3)


@pytest.mark.parametrize("bucket", ["issued", "reserved"])
def test_is_consumable_cannot_be_toggled_while_stock_is_issued_or_reserved(bucket):
    space, _, client, product = world(False, slug=f"flend-cons-{bucket}", available_quantity=3, **{f"{bucket}_quantity": 1})
    space.enabled_features = sorted({*(space.enabled_features or []), "inventory.consumables"})
    space.save(update_fields=["enabled_features"])
    response = client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"is_consumable": True}, format="json")
    assert response.status_code == 409 and response.data["code"] == "consumable_toggle_blocked"
    assert not InventoryProduct.objects.get(pk=product.pk).is_consumable


def test_is_consumable_can_be_toggled_when_nothing_is_out():
    space, _, client, product = world(False, slug="flend-cons-idle")
    space.enabled_features = sorted({*(space.enabled_features or []), "inventory.consumables"})
    space.save(update_fields=["enabled_features"])
    response = client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"is_consumable": True}, format="json")
    assert response.status_code == 200
