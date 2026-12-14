"""Mutation pins (decision 457, MUT-A): reserve / issue / return quantity math for request items."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.accounts.models import User
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.inventory import availability
from apps.inventory.availability import InsufficientStock
from apps.inventory.availability_stock import save_stock_change
from apps.inventory.models import InventoryAsset, InventoryProduct
from tests.return_helpers import make_product, make_space, make_user

pytestmark = pytest.mark.django_db

FIELDS = ["available_quantity", "reserved_quantity", "issued_quantity", "damaged_quantity", "lost_quantity",
          "needs_fix_quantity", "total_quantity"]
ATOMIC = "apps.inventory.availability_requests.connection"
SAVE = "apps.inventory.availability_requests.save_stock_change"


def row(product):
    fresh = InventoryProduct.objects.get(pk=product.pk)
    return tuple(getattr(fresh, name) for name in FIELDS)


def loan(space, *lines, status=HardwareRequest.Status.ACCEPTED):
    """lines: (product, requested, accepted[, issued]) -> a request with one item per line."""
    requester = make_user(f"aqr-{space.slug}-{HardwareRequest.objects.count()}", access_status=User.AccessStatus.ACTIVE)
    request = HardwareRequest.objects.create(makerspace=space, requester=requester,
                                             requester_username=requester.username, status=status)
    items = [HardwareRequestItem.objects.create(request=request, product=line[0], requested_quantity=line[1],
                                                accepted_quantity=line[2], issued_quantity=(line[3] if len(line) > 3 else 0))
             for line in lines]
    return request, items


def stocked(space, name="Item", **buckets):
    buckets.setdefault("total_quantity", 100)
    return make_product(space, name=name, available_quantity=buckets.pop("available_quantity", 10), **buckets)


def test_reserve_moves_the_aggregated_accepted_units_per_product_and_skips_zero_lines():
    space = make_space("aqr-reserve")
    one, two = stocked(space, "One", available_quantity=10), stocked(space, "Two", available_quantity=5)
    request, _ = loan(space, (one, 5, 3), (one, 4, 2), (two, 9, 0), (two, 1, 1))
    with patch(SAVE, wraps=save_stock_change) as saved:
        availability.reserve_for_request(request)
    assert row(one) == (5, 5, 0, 0, 0, 0, 100)  # 3 + 2 on one product
    assert row(two) == (4, 1, 0, 0, 0, 0, 100)
    assert [call.kwargs["update_fields"] for call in saved.call_args_list] == [
        ["available_quantity", "reserved_quantity", "updated_at"]] * 2


def test_reserve_takes_exactly_the_available_stock_and_refuses_one_more():
    space = make_space("aqr-reserve-edge")
    product = stocked(space, available_quantity=4)
    request, _ = loan(space, (product, 4, 4))
    availability.reserve_for_request(request)
    assert row(product) == (0, 4, 0, 0, 0, 0, 100)
    again, _ = loan(space, (product, 1, 1))
    with pytest.raises(InsufficientStock) as caught:
        availability.reserve_for_request(again)
    assert str(caught.value) == f"Insufficient stock for product {product.pk}: requested 1, available 0."
    assert row(product) == (0, 4, 0, 0, 0, 0, 100)


def test_reserve_refuses_to_run_outside_a_transaction():
    space = make_space("aqr-reserve-atomic")
    product = stocked(space)
    request, _ = loan(space, (product, 1, 1))
    with patch(ATOMIC, SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError, match="reserve_for_request must be called inside transaction.atomic()."):
            availability.reserve_for_request(request)


def test_the_individual_guard_runs_under_the_reservation_with_the_aggregated_quantity():
    space = make_space("aqr-guard")
    product = stocked(space, available_quantity=10)
    request, _ = loan(space, (product, 2, 2), (product, 3, 3))
    with patch("apps.inventory.availability_requests.assert_individual_assets_available") as guard:
        availability.reserve_for_request(request)
    assert guard.call_count == 1
    assert guard.call_args.args[0].pk == product.pk and guard.call_args.args[1] == 5


@pytest.mark.parametrize("assets, reserved, required, refused", [
    (3, 0, 3, False), (2, 0, 3, True), (4, 1, 3, False), (3, 1, 3, True), (1, 0, 1, False),
])
def test_individual_assets_must_cover_the_request_plus_every_outstanding_reservation(assets, reserved, required, refused):
    space = make_space(f"aqr-individual-{assets}-{reserved}-{required}")
    product = make_product(space, tracking_mode="individual", total_quantity=20, available_quantity=10,
                           reserved_quantity=reserved)
    for n in range(assets):
        InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"T{n}", status="available")
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="out", status="issued")
    if refused:
        with pytest.raises(InsufficientStock) as caught:
            availability.assert_individual_assets_available(product, required)
        assert str(caught.value) == (f"Insufficient available assets for product {product.pk}: requested {required}, "
                                     f"already reserved {reserved}, available assets {assets}.")
    else:
        assert availability.assert_individual_assets_available(product, required) is None


def test_the_individual_guard_ignores_quantity_tracked_products_and_non_positive_asks():
    space = make_space("aqr-guard-skip")
    plain = stocked(space)
    individual = make_product(space, "Ind", tracking_mode="individual", total_quantity=5, available_quantity=5)
    assert availability.assert_individual_assets_available(plain, 50) is None
    assert availability.assert_individual_assets_available(individual, 0) is None
    assert availability.assert_individual_assets_available(individual, "-3") is None
    with pytest.raises(InsufficientStock):
        availability.assert_individual_assets_available(individual, "1")  # coerced; no assets exist


def _reserved(space, name, reserved=6, issued=0):
    return make_product(space, name=name, total_quantity=100, available_quantity=10, reserved_quantity=reserved,
                        issued_quantity=issued)


def test_issue_moves_accepted_units_out_of_reserved_and_records_the_item_counts():
    space = make_space("aqr-issue")
    one, two = _reserved(space, "One"), _reserved(space, "Two", reserved=2)
    request, (a, skipped, b) = loan(space, (one, 4, 4), (one, 1, 0), (two, 2, 2))
    with patch(SAVE, wraps=save_stock_change) as saved:
        availability.issue_items(request)
    assert row(one) == (10, 2, 4, 0, 0, 0, 100) and row(two) == (10, 0, 2, 0, 0, 0, 100)
    assert [call.kwargs["update_fields"] for call in saved.call_args_list] == [
        ["reserved_quantity", "issued_quantity", "updated_at"]] * 2
    for item in (a, skipped, b):
        item.refresh_from_db()
    assert (a.issued_quantity, a.needs_fix_quantity) == (4, 0)
    assert (skipped.issued_quantity, skipped.needs_fix_quantity) == (0, 0)  # an unaccepted line is untouched
    assert (b.issued_quantity, b.needs_fix_quantity) == (2, 0)


@pytest.mark.parametrize("disposition, product_row, item_fix, fields", [
    ("needs_fix", (10, 0, 3, 0, 0, 1, 100), 1,
     ["reserved_quantity", "issued_quantity", "updated_at", "needs_fix_quantity"]),
    ("remove", (10, 0, 3, 0, 0, 0, 99), 0,
     ["reserved_quantity", "issued_quantity", "updated_at", "total_quantity"]),
])
def test_issue_parks_or_scraps_units_rejected_as_broken_at_handover(disposition, product_row, item_fix, fields):
    space = make_space(f"aqr-issue-{disposition}")
    product = _reserved(space, "Broken", reserved=4)
    request, (item,) = loan(space, (product, 4, 4))
    with patch(SAVE, wraps=save_stock_change) as saved:
        availability.issue_items(request, {item.id: (1, disposition)})
    assert row(product) == product_row
    assert saved.call_args.kwargs["update_fields"] == fields
    item.refresh_from_db()
    assert (item.issued_quantity, item.needs_fix_quantity) == (3, item_fix)


def test_issue_ignores_a_zero_or_negative_broken_count_and_defaults_the_disposition():
    space = make_space("aqr-issue-zero")
    product = _reserved(space, "Zero", reserved=3)
    request, (item,) = loan(space, (product, 3, 3))
    availability.issue_items(request, {item.id: (-5, "remove")})
    assert row(product) == (10, 0, 3, 0, 0, 0, 100)
    item.refresh_from_db()
    assert (item.issued_quantity, item.needs_fix_quantity) == (3, 0)


def test_issue_with_every_unit_broken_issues_nothing_but_still_leaves_reserved():
    space = make_space("aqr-issue-all")
    product = _reserved(space, "All", reserved=2)
    request, (item,) = loan(space, (product, 2, 2))
    availability.issue_items(request, {item.id: ("2", "needs_fix")})
    assert row(product) == (10, 0, 0, 0, 0, 2, 100)
    item.refresh_from_db()
    assert (item.issued_quantity, item.needs_fix_quantity) == (0, 2)


def test_issue_refuses_more_broken_than_accepted_and_more_than_reserved():
    space = make_space("aqr-issue-refuse")
    product = _reserved(space, "Few", reserved=2)
    request, (item,) = loan(space, (product, 3, 3))
    with pytest.raises(InsufficientStock) as caught:
        availability.issue_items(request, {item.id: (4, "needs_fix")})
    assert str(caught.value) == "Cannot reject 4 as broken: only 3 accepted."
    with pytest.raises(InsufficientStock) as caught:
        availability.issue_items(request)  # accepted 3 but only 2 reserved
    assert str(caught.value) == f"Insufficient reserved stock for product {product.pk}: requested 3, reserved 2."
    assert row(product) == (10, 2, 0, 0, 0, 0, 100)
    exact, (item2,) = loan(space, (product, 2, 2))
    availability.issue_items(exact)  # exactly the reserved units
    assert row(product) == (10, 0, 2, 0, 0, 0, 100)


def test_issue_refuses_to_run_outside_a_transaction():
    space = make_space("aqr-issue-atomic")
    request, _ = loan(space, (_reserved(space, "A"), 1, 1))
    with patch(ATOMIC, SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError, match="issue_items must be called inside transaction.atomic()."):
            availability.issue_items(request)


SHELF = dict(total_quantity=100, available_quantity=4, needs_fix_quantity=3)


@pytest.mark.parametrize("call, quantity, expected, fields", [
    (availability.repair_from_needs_fix, 3, (7, 0, 0, 0, 0, 0, 100),
     ["needs_fix_quantity", "available_quantity", "updated_at"]),
    (availability.move_available_to_needs_fix, 4, (0, 0, 0, 0, 0, 7, 100),
     ["available_quantity", "needs_fix_quantity", "updated_at"]),
    (availability.scrap_from_needs_fix, 3, (4, 0, 0, 0, 0, 0, 97),
     ["needs_fix_quantity", "total_quantity", "updated_at"]),
])
def test_the_needs_fix_shelf_moves_exactly_the_stock_it_holds(call, quantity, expected, fields):
    space = make_space(f"aqr-shelf-{call.__name__}")
    product = make_product(space, **SHELF)
    with patch(SAVE, wraps=save_stock_change) as saved:
        locked = call(product, quantity)
    assert row(product) == expected and locked.pk == product.pk
    assert saved.call_args.kwargs["update_fields"] == fields


@pytest.mark.parametrize("call, name, bucket, held", [
    (availability.repair_from_needs_fix, "repair", "unallocated units on the shelf", 3),
    (availability.move_available_to_needs_fix, "move", "available", 4),
    (availability.scrap_from_needs_fix, "scrap", "unallocated units on the shelf", 3),
])
def test_the_needs_fix_shelf_refuses_zero_negative_and_too_many(call, name, bucket, held):
    space = make_space(f"aqr-shelf-refuse-{name}")
    product = make_product(space, **SHELF)
    for bad in (0, -1, held + 1):
        with pytest.raises(InsufficientStock) as caught:
            call(product, bad)
        assert str(caught.value) == f"Cannot {name} {bad}: only {held} {bucket}."
    assert row(product) == (4, 0, 0, 0, 0, 3, 100)


def test_the_needs_fix_shelf_refuses_to_run_outside_a_transaction():
    space = make_space("aqr-shelf-atomic")
    product = make_product(space, **SHELF)
    with patch(ATOMIC, SimpleNamespace(in_atomic_block=False)):
        for call in (availability.repair_from_needs_fix, availability.move_available_to_needs_fix,
                     availability.scrap_from_needs_fix):
            with pytest.raises(RuntimeError, match=f"{call.__name__} must be called inside transaction.atomic()."):
                call(product, 1)


def test_return_moves_issued_units_into_the_three_outcome_buckets_and_the_item_counters():
    space = make_space("aqr-return")
    product = make_product(space, total_quantity=100, available_quantity=1, issued_quantity=9)
    untouched = make_product(space, "Untouched", total_quantity=10, available_quantity=1, issued_quantity=5)
    request, (item, idle) = loan(space, (product, 9, 9, 9), (untouched, 5, 5, 5), status="issued")
    resolutions = [{"item": item, "returned": 3, "damaged": 2, "missing": 1},
                   {"item": idle, "returned": 0, "damaged": 0, "missing": 0}]
    with patch("apps.inventory.availability_returns.save_stock_change", wraps=save_stock_change) as saved:
        availability.return_items(request, resolutions)
    assert row(product) == (4, 0, 3, 2, 1, 0, 100)
    assert row(untouched) == (1, 0, 5, 0, 0, 0, 10)
    assert saved.call_count == 1
    assert saved.call_args.kwargs["update_fields"] == [
        "issued_quantity", "available_quantity", "damaged_quantity", "lost_quantity", "updated_at"]
    item.refresh_from_db()
    idle.refresh_from_db()
    assert (item.returned_quantity, item.damaged_quantity, item.missing_quantity) == (3, 2, 1)
    assert (idle.returned_quantity, idle.damaged_quantity, idle.missing_quantity) == (0, 0, 0)


def test_return_takes_exactly_what_is_issued_and_refuses_more_without_writing():
    space = make_space("aqr-return-edge")
    product = make_product(space, total_quantity=100, available_quantity=0, issued_quantity=4)
    request, (item,) = loan(space, (product, 4, 4, 4), status="issued")
    with pytest.raises(InsufficientStock) as caught:
        availability.return_items(request, [{"item": item, "returned": 3, "damaged": 1, "missing": 1}])
    assert str(caught.value) == f"Insufficient issued stock for product {product.pk}: returning 5, issued 4."
    assert row(product) == (0, 0, 4, 0, 0, 0, 100)
    availability.return_items(request, [{"item": item, "returned": 2, "damaged": 1, "missing": 1}])
    assert row(product) == (2, 0, 0, 1, 1, 0, 100)


def test_return_refuses_to_run_outside_a_transaction():
    space = make_space("aqr-return-atomic")
    product = make_product(space, total_quantity=10, available_quantity=0, issued_quantity=1)
    request, (item,) = loan(space, (product, 1, 1, 1), status="issued")
    with patch("apps.inventory.availability_returns.connection", SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError, match="return_items must be called inside transaction.atomic()."):
            availability.return_items(request, [{"item": item, "returned": 1, "damaged": 0, "missing": 0}])
