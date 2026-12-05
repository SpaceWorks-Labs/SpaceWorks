"""Mutation pins (decision 457, MUT-A): the signed-delta quantity adjustments and the direct issue/return moves."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.audit.models import AuditLog
from apps.inventory import availability, availability_quantities as quantities
from apps.inventory.availability import InsufficientStock
from apps.inventory.availability_stock import save_stock_change
from apps.inventory.models import InventoryProduct
from apps.operations.models import InventoryAdjustment
from tests.return_helpers import make_member, make_product, make_space

pytestmark = pytest.mark.django_db

# Distinct primes so every addend of the recomputed total matters.
PRIMES = dict(available_quantity=3, reserved_quantity=5, issued_quantity=7, damaged_quantity=11, lost_quantity=13,
              needs_fix_quantity=17)
FIELDS = ["available_quantity", "reserved_quantity", "issued_quantity", "damaged_quantity", "lost_quantity",
          "needs_fix_quantity", "total_quantity"]


def primes_product(slug, total=60, **override):
    space = make_space(slug)
    return make_product(space, total_quantity=total, **{**PRIMES, **override})


def row(product):
    fresh = InventoryProduct.objects.get(pk=product.pk)
    return tuple(getattr(fresh, name) for name in FIELDS)


def adjusted_audit(product):
    return AuditLog.objects.get(action="inventory.quantity_adjusted", target_id=str(product.pk))


def test_adjust_applies_signed_deltas_recomputes_the_total_and_writes_the_ledger():
    product = primes_product("aqp-adjust")
    actor = make_member("aqp-adjust-sm", product.makerspace)
    stale = InventoryProduct.objects.get(pk=product.pk)
    stale.available_quantity = 999  # a stale caller copy: the locked row is the truth
    with patch("apps.inventory.availability_quantities.save_stock_change", wraps=save_stock_change) as saved:
        locked = availability.adjust_quantities(stale, delta_available=4, delta_damaged=-2, delta_lost=-13,
                                                reason="recount", actor=actor)
    assert (locked.available_quantity, locked.damaged_quantity, locked.lost_quantity) == (7, 9, 0)
    assert row(product) == (7, 5, 7, 9, 0, 17, 45)  # total = 7+5+7+9+0+17
    assert saved.call_args.kwargs["update_fields"] == [
        "available_quantity", "damaged_quantity", "lost_quantity", "total_quantity", "updated_at"]
    adjustment = InventoryAdjustment.objects.get(product=product)
    assert (adjustment.delta_available, adjustment.delta_damaged, adjustment.delta_lost) == (4, -2, -13)
    assert (adjustment.reason, adjustment.created_by_id, adjustment.makerspace_id) == (
        "recount", actor.pk, product.makerspace_id)
    log = adjusted_audit(product)
    assert log.meta == {"delta_available": 4, "delta_damaged": -2, "delta_lost": -13, "reason": "recount"}
    assert log.actor_id == actor.pk and log.makerspace_id == product.makerspace_id


def test_adjust_returns_the_adjustment_only_when_asked():
    product = primes_product("aqp-return")
    actor = make_member("aqp-return-sm", product.makerspace)
    plain = availability.adjust_quantities(product, delta_available=1, delta_damaged=0, delta_lost=0,
                                           reason="r", actor=actor)
    assert isinstance(plain, InventoryProduct)
    pair = availability.adjust_quantities(product, delta_available=1, delta_damaged=0, delta_lost=0,
                                          reason="r2", actor=actor, _return_adjustment=True)
    locked, adjustment = pair
    assert locked.available_quantity == 5 and adjustment.reason == "r2"
    assert InventoryAdjustment.objects.filter(product=product).count() == 2


@pytest.mark.parametrize("deltas", [
    dict(delta_available=-4, delta_damaged=0, delta_lost=0),
    dict(delta_available=0, delta_damaged=-12, delta_lost=0),
    dict(delta_available=0, delta_damaged=0, delta_lost=-14),
])
def test_adjust_refuses_to_make_any_single_bucket_negative_and_writes_nothing(deltas):
    product = primes_product("aqp-negative")
    actor = make_member("aqp-negative-sm", product.makerspace)
    with pytest.raises(InsufficientStock, match="Quantity adjustment cannot make a bucket negative."):
        availability.adjust_quantities(product, reason="x", actor=actor, **deltas)
    assert row(product) == (3, 5, 7, 11, 13, 17, 60)
    assert InventoryAdjustment.objects.filter(product=product).count() == 0
    assert not AuditLog.objects.filter(action="inventory.quantity_adjusted").exists()


def test_adjust_allows_a_bucket_to_reach_exactly_zero():
    product = primes_product("aqp-zero")
    actor = make_member("aqp-zero-sm", product.makerspace)
    availability.adjust_quantities(product, delta_available=-3, delta_damaged=-11, delta_lost=-13, reason="z",
                                   actor=actor)
    assert row(product) == (0, 5, 7, 0, 0, 17, 29)


@pytest.mark.parametrize("bad", [True, False, "3", 0, -1, 2.5, None])
def test_consume_refuses_anything_but_a_positive_whole_number(bad):
    product = primes_product("aqp-consume-bad")
    actor = make_member("aqp-consume-bad-sm", product.makerspace)
    for call in (availability.consume_available, quantities.consume_available_with_adjustment):
        with pytest.raises(InsufficientStock, match="Consumption quantity must be a positive integer."):
            call(product, bad, "use", actor)
    assert row(product) == (3, 5, 7, 11, 13, 17, 60)


def test_consume_takes_whole_units_from_available_through_the_ledger():
    product = primes_product("aqp-consume")
    actor = make_member("aqp-consume-sm", product.makerspace)
    locked = availability.consume_available(product, 2, "workshop use", actor)
    assert locked.available_quantity == 1
    assert row(product) == (1, 5, 7, 11, 13, 17, 54)
    adjustment = InventoryAdjustment.objects.get(product=product)
    assert (adjustment.delta_available, adjustment.delta_damaged, adjustment.delta_lost) == (-2, 0, 0)
    assert adjustment.reason == "workshop use" and adjustment.created_by_id == actor.pk
    assert adjusted_audit(product).meta == {
        "delta_available": -2, "delta_damaged": 0, "delta_lost": 0, "reason": "workshop use"}
    with pytest.raises(InsufficientStock):
        availability.consume_available(product, 2, "too many", actor)


def test_consume_with_adjustment_returns_the_product_and_the_ledger_row():
    product = primes_product("aqp-consume-pair")
    actor = make_member("aqp-consume-pair-sm", product.makerspace)
    locked, adjustment = quantities.consume_available_with_adjustment(product, 3, "receipt", actor)
    assert locked.available_quantity == 0 and row(product)[0] == 0
    assert (adjustment.delta_available, adjustment.delta_damaged, adjustment.delta_lost, adjustment.reason) == (
        -3, 0, 0, "receipt")
    assert adjustment.pk == InventoryAdjustment.objects.get(product=product).pk


@pytest.mark.parametrize("quantity", [0, -1, "0"])
def test_triage_refuses_a_non_positive_quantity(quantity):
    product = primes_product("aqp-triage-bad")
    actor = make_member("aqp-triage-bad-sm", product.makerspace)
    with pytest.raises(InsufficientStock, match="Triage quantity must be positive."):
        availability.move_available_to_triage_bucket(product, quantity, outcome="damaged", reason="r", actor=actor)
    assert row(product) == (3, 5, 7, 11, 13, 17, 60)


@pytest.mark.parametrize("outcome, expected, deltas", [
    ("damaged", (1, 5, 7, 13, 13, 17, 56), (-2, 2, 0)),
    ("missing", (1, 5, 7, 11, 15, 17, 56), (-2, 0, 2)),
])
def test_triage_moves_available_stock_to_the_damaged_or_lost_bucket(outcome, expected, deltas):
    product = primes_product(f"aqp-triage-{outcome}")
    actor = make_member(f"aqp-triage-{outcome}-sm", product.makerspace)
    availability.move_available_to_triage_bucket(product, "2", outcome=outcome, reason="triage", actor=actor)
    assert row(product) == expected
    adjustment = InventoryAdjustment.objects.get(product=product)
    assert (adjustment.delta_available, adjustment.delta_damaged, adjustment.delta_lost) == deltas
    assert adjusted_audit(product).meta == {"delta_available": deltas[0], "delta_damaged": deltas[1],
                                            "delta_lost": deltas[2], "reason": "triage"}


def test_triage_to_needs_fix_moves_the_units_recomputes_the_total_and_audits_the_bucket():
    product = primes_product("aqp-triage-fix")
    actor = make_member("aqp-triage-fix-sm", product.makerspace)
    with patch("apps.inventory.availability_quantities.save_stock_change", wraps=save_stock_change) as saved:
        locked = availability.move_available_to_triage_bucket(product, 3, outcome="needs_fix", reason="bent", actor=actor)
    assert (locked.available_quantity, locked.needs_fix_quantity) == (0, 20)  # moving all 3 available is allowed
    assert row(product) == (0, 5, 7, 11, 13, 20, 56)  # the total is the recomputed bucket sum, not the stored 60
    assert saved.call_args.kwargs["update_fields"] == [
        "available_quantity", "needs_fix_quantity", "total_quantity", "updated_at"]
    adjustment = InventoryAdjustment.objects.get(product=product)
    assert (adjustment.delta_available, adjustment.delta_damaged, adjustment.delta_lost) == (-3, 0, 0)
    assert (adjustment.reason, adjustment.created_by_id, adjustment.makerspace_id) == (
        "bent", actor.pk, product.makerspace_id)
    log = adjusted_audit(product)
    assert log.meta == {"delta_available": -3, "delta_damaged": 0, "delta_lost": 0, "target_bucket": "needs_fix",
                        "reason": "bent"}
    assert log.actor_id == actor.pk


def test_triage_to_needs_fix_refuses_more_than_available_with_the_counts_named():
    product = primes_product("aqp-triage-short")
    actor = make_member("aqp-triage-short-sm", product.makerspace)
    with pytest.raises(InsufficientStock) as caught:
        availability.move_available_to_triage_bucket(product, 4, outcome="needs_fix", reason="r", actor=actor)
    assert str(caught.value) == "Cannot move 4: only 3 available."
    assert row(product) == (3, 5, 7, 11, 13, 17, 60)


def test_triage_refuses_an_unknown_outcome_before_it_checks_the_transaction():
    product = primes_product("aqp-triage-unknown")
    actor = make_member("aqp-triage-unknown-sm", product.makerspace)
    with patch("apps.inventory.availability_quantities.connection", SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(InsufficientStock, match="Unsupported triage inventory outcome."):
            availability.move_available_to_triage_bucket(product, 1, outcome="bogus", reason="r", actor=actor)
        with pytest.raises(RuntimeError, match="move_available_to_triage_bucket must be called inside transaction.atomic()."):
            availability.move_available_to_triage_bucket(product, 1, outcome="needs_fix", reason="r", actor=actor)


def test_issue_available_moves_units_to_issued_and_never_below_zero():
    product = primes_product("aqp-issue")
    with patch("apps.inventory.availability_quantities.save_stock_change", wraps=save_stock_change) as saved:
        availability.issue_available(product, 3)  # exactly what is available
    assert saved.call_args.kwargs["update_fields"] == ["available_quantity", "issued_quantity", "updated_at"]
    assert row(product) == (0, 5, 10, 11, 13, 17, 60)
    with pytest.raises(InsufficientStock) as caught:
        availability.issue_available(product, 1)
    assert str(caught.value) == f"Insufficient stock for product {product.pk}: requested 1, available 0."
    assert row(product) == (0, 5, 10, 11, 13, 17, 60)


def test_return_to_available_mirrors_issue_available():
    product = primes_product("aqp-back")
    with patch("apps.inventory.availability_quantities.save_stock_change", wraps=save_stock_change) as saved:
        availability.return_to_available(product, 7)  # exactly what is issued
    assert saved.call_args.kwargs["update_fields"] == ["issued_quantity", "available_quantity", "updated_at"]
    assert row(product) == (10, 5, 0, 11, 13, 17, 60)
    with pytest.raises(InsufficientStock) as caught:
        availability.return_to_available(product, 1)
    assert str(caught.value) == f"Insufficient issued stock for product {product.pk}: returning 1, issued 0."


def test_the_direct_moves_refuse_to_run_outside_a_transaction():
    product = primes_product("aqp-atomic")
    with patch("apps.inventory.availability_quantities.connection", SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError, match="issue_available must be called inside transaction.atomic()."):
            availability.issue_available(product, 1)
        with pytest.raises(RuntimeError, match="return_to_available must be called inside transaction.atomic()."):
            availability.return_to_available(product, 1)
    assert row(product) == (3, 5, 7, 11, 13, 17, 60)
