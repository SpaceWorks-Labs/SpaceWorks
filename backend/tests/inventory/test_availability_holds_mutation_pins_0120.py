"""Mutation pins (decision 457, MUT-A): reservation releases, waitlist holds, transfers and stocktake deltas."""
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


def row(product):
    fresh = InventoryProduct.objects.get(pk=product.pk)
    return tuple(getattr(fresh, name) for name in FIELDS)


def accepted_request(space, *lines):
    requester = make_user(f"ahp-{space.slug}", access_status=User.AccessStatus.ACTIVE)
    request = HardwareRequest.objects.create(makerspace=space, requester=requester,
                                             requester_username=requester.username, status="accepted")
    for product, accepted in lines:
        HardwareRequestItem.objects.create(request=request, product=product, requested_quantity=max(accepted, 1),
                                           accepted_quantity=accepted)
    return request


def test_releasing_a_request_returns_each_products_aggregated_accepted_units_to_available():
    space = make_space("ahp-release")
    one = make_product(space, "One", total_quantity=20, available_quantity=1, reserved_quantity=5)
    two = make_product(space, "Two", total_quantity=20, available_quantity=1, reserved_quantity=2)
    request = accepted_request(space, (one, 3), (one, 2), (two, 0), (two, 1))
    with patch("apps.inventory.availability_reservations.save_stock_change", wraps=save_stock_change) as saved:
        released = availability.release_request_reservation(request)
    assert released == {one.pk: 5, two.pk: 1}
    assert row(one) == (6, 0, 0, 0, 0, 0, 20) and row(two) == (2, 1, 0, 0, 0, 0, 20)
    assert [call.kwargs["update_fields"] for call in saved.call_args_list] == [
        ["available_quantity", "reserved_quantity", "updated_at"]] * 2


def test_releasing_more_than_is_reserved_names_the_counts_and_writes_nothing_for_that_product():
    space = make_space("ahp-release-short")
    product = make_product(space, total_quantity=20, available_quantity=1, reserved_quantity=1)
    request = accepted_request(space, (product, 2))
    with pytest.raises(InsufficientStock) as caught:
        availability.release_request_reservation(request)
    assert str(caught.value) == f"Insufficient reserved stock for product {product.pk}: releasing 2, reserved 1."
    assert row(product) == (1, 1, 0, 0, 0, 0, 20)


def test_a_request_with_nothing_accepted_releases_nothing():
    space = make_space("ahp-release-none")
    product = make_product(space, total_quantity=20, available_quantity=1, reserved_quantity=1)
    assert availability.release_request_reservation(accepted_request(space, (product, 0))) == {}
    assert row(product) == (1, 1, 0, 0, 0, 0, 20)


def test_reservation_moves_refuse_to_run_outside_a_transaction():
    space = make_space("ahp-atomic")
    product = make_product(space, total_quantity=10, available_quantity=5, reserved_quantity=1)
    request = accepted_request(space, (product, 1))
    with patch("apps.inventory.availability_reservations.connection", SimpleNamespace(in_atomic_block=False)):
        for name, call in (("release_request_reservation", lambda: availability.release_request_reservation(request)),
                           ("hold_for_waitlist", lambda: availability.hold_for_waitlist(product.pk, 1)),
                           ("release_waitlist_hold", lambda: availability.release_waitlist_hold(product.pk, 1))):
            with pytest.raises(RuntimeError) as caught:
                call()
            assert str(caught.value) == f"{name} must be called inside transaction.atomic()."
    assert row(product) == (5, 1, 0, 0, 0, 0, 10)


def test_a_waitlist_hold_moves_available_to_reserved_and_refuses_one_unit_too_many():
    space = make_space("ahp-hold")
    product = make_product(space, total_quantity=10, available_quantity=3)
    with patch("apps.inventory.availability_reservations.save_stock_change", wraps=save_stock_change) as saved:
        held = availability.hold_for_waitlist(product.pk, "3")
    assert held.pk == product.pk and (held.available_quantity, held.reserved_quantity) == (0, 3)
    assert saved.call_args.kwargs["update_fields"] == ["available_quantity", "reserved_quantity", "updated_at"]
    with pytest.raises(InsufficientStock) as caught:
        availability.hold_for_waitlist(product.pk, 1)
    assert str(caught.value) == f"Insufficient stock for product {product.pk}: requested 1, available 0."
    assert row(product) == (0, 3, 0, 0, 0, 0, 10)


def test_a_waitlist_hold_on_an_individual_product_is_guarded_by_its_asset_rows():
    space = make_space("ahp-hold-individual")
    product = make_product(space, tracking_mode="individual", total_quantity=10, available_quantity=5)
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="only", status="available")
    with pytest.raises(InsufficientStock, match="Insufficient available assets"):
        availability.hold_for_waitlist(product.pk, 2)
    assert row(product) == (5, 0, 0, 0, 0, 0, 10)
    assert availability.hold_for_waitlist(product.pk, 1).reserved_quantity == 1


def test_releasing_a_waitlist_hold_returns_the_units_and_ignores_a_non_positive_count():
    space = make_space("ahp-unhold")
    product = make_product(space, total_quantity=10, available_quantity=0, reserved_quantity=2)
    assert availability.release_waitlist_hold(product.pk, 0).pk == product.pk
    assert availability.release_waitlist_hold(product.pk, -4).pk == product.pk
    assert row(product) == (0, 2, 0, 0, 0, 0, 10)
    released = availability.release_waitlist_hold(product.pk, 2)
    assert (released.available_quantity, released.reserved_quantity) == (2, 0)
    with pytest.raises(InsufficientStock) as caught:
        availability.release_waitlist_hold(product.pk, 1)
    assert str(caught.value) == f"Insufficient reserved stock for product {product.pk}: releasing 1, reserved 0."


# ---- transfers --------------------------------------------------------------------------------------------


def test_a_transfer_moves_available_and_total_between_two_rows_in_one_call():
    space = make_space("ahp-transfer")
    source = make_product(space, "Src", total_quantity=8, available_quantity=5, reserved_quantity=3)
    target = make_product(space, "Dst", total_quantity=4, available_quantity=1)
    with patch("apps.inventory.availability_transfers.save_stock_change", wraps=save_stock_change) as saved:
        out, into = availability.transfer_available_quantity(source, target, "2")
    assert (out.pk, into.pk) == (source.pk, target.pk)
    assert row(source) == (3, 3, 0, 0, 0, 0, 6) and row(target) == (3, 0, 0, 0, 0, 0, 6)
    assert [call.kwargs["update_fields"] for call in saved.call_args_list] == [
        ["available_quantity", "total_quantity", "updated_at"]] * 2


def test_a_transfer_can_take_every_available_unit_and_refuses_one_more():
    space = make_space("ahp-transfer-edge")
    source = make_product(space, "Src", total_quantity=3, available_quantity=3)
    target = make_product(space, "Dst", total_quantity=0, available_quantity=0)
    availability.transfer_available_quantity(source, target, 3)
    assert row(source) == (0, 0, 0, 0, 0, 0, 0) and row(target) == (3, 0, 0, 0, 0, 0, 3)
    with pytest.raises(InsufficientStock) as caught:
        availability.transfer_available_quantity(source, target, 1)
    assert str(caught.value) == f"Insufficient stock for product {source.pk}: requested 1, available 0."


def test_a_transfer_is_refused_when_only_reserved_stock_covers_it():
    space = make_space("ahp-transfer-reserved")
    source = make_product(space, "Src", total_quantity=7, available_quantity=2, reserved_quantity=5)
    target = make_product(space, "Dst", total_quantity=0, available_quantity=0)
    with pytest.raises(InsufficientStock) as caught:
        availability.transfer_available_quantity(source, target, 3)
    assert str(caught.value) == f"Insufficient stock for product {source.pk}: requested 3, available 2."
    assert row(source) == (2, 5, 0, 0, 0, 0, 7) and row(target) == (0, 0, 0, 0, 0, 0, 0)


def test_a_transfer_needs_a_positive_count_and_to_itself_is_a_no_op():
    space = make_space("ahp-transfer-guard")
    source = make_product(space, "Src", total_quantity=3, available_quantity=3)
    target = make_product(space, "Dst", total_quantity=0, available_quantity=0)
    for bad in (0, -2, "0"):
        with pytest.raises(InsufficientStock, match="Transfer quantity must be positive."):
            availability.transfer_available_quantity(source, target, bad)
    assert availability.transfer_available_quantity(source, source, 2) == (source, source)
    assert row(source) == (3, 0, 0, 0, 0, 0, 3)
    with patch("apps.inventory.availability_transfers.connection", SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError) as caught:
            availability.transfer_available_quantity(source, target, 1)
    assert str(caught.value) == "transfer_available_quantity must be called inside transaction.atomic()."


# ---- stocktake --------------------------------------------------------------------------------------------


def test_a_stocktake_delta_applies_each_bucket_and_recomputes_the_total_from_all_six():
    space = make_space("ahp-stocktake")
    product = make_product(space, total_quantity=60, available_quantity=3, reserved_quantity=5, issued_quantity=7,
                           damaged_quantity=11, lost_quantity=13, needs_fix_quantity=17)
    with patch("apps.inventory.availability_transfers.save_stock_change", wraps=save_stock_change) as saved:
        availability.apply_stocktake_delta(product, delta_available=2, delta_damaged=-11, delta_lost=1)
    assert row(product) == (5, 5, 7, 0, 14, 17, 48)
    assert saved.call_args.kwargs["update_fields"] == [
        "available_quantity", "damaged_quantity", "lost_quantity", "total_quantity", "updated_at"]


@pytest.mark.parametrize("deltas", [dict(delta_available=-4), dict(delta_damaged=-12), dict(delta_lost=-14)])
def test_a_stocktake_delta_that_would_go_negative_is_refused_and_saves_nothing(deltas):
    space = make_space("ahp-stocktake-neg")
    product = make_product(space, total_quantity=60, available_quantity=3, reserved_quantity=5, issued_quantity=7,
                           damaged_quantity=11, lost_quantity=13, needs_fix_quantity=17)
    with pytest.raises(InsufficientStock, match="Stocktake adjustment would make inventory negative."):
        availability.apply_stocktake_delta(product, **deltas)
    assert row(product) == (3, 5, 7, 11, 13, 17, 60)
    product = InventoryProduct.objects.get(pk=product.pk)  # the refused call left the instance dirty
    availability.apply_stocktake_delta(product, delta_available=-3, delta_damaged=-11, delta_lost=-13)  # zero is fine
    assert row(product) == (0, 5, 7, 0, 0, 17, 29)


def test_a_stocktake_delta_refuses_to_run_outside_a_transaction():
    space = make_space("ahp-stocktake-atomic")
    product = make_product(space, total_quantity=5, available_quantity=5)
    with patch("apps.inventory.availability_transfers.connection", SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError) as caught:
            availability.apply_stocktake_delta(product, delta_available=1)
    assert str(caught.value) == "apply_stocktake_delta must be called inside transaction.atomic()."
