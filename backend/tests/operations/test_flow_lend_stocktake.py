"""FLOW-LEND (decision 1138): a shelf count expects available + reserved-not-issued and adjusts only available."""
import pytest

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.operations import services_stocktake_workflow as flow
from apps.operations.models import StocktakeLine
from tests.return_helpers import make_member, make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]


def counted(slug, counted_quantity, **buckets):
    space = make_space(slug)
    actor = make_member(f"{slug}-actor", space)
    product = make_product(space, **buckets)
    session = flow.create_stocktake(actor, space, {})
    line = flow.add_stocktake_line(actor, session, {"product_id": product.pk, "counted_quantity": counted_quantity})
    flow.complete_stocktake(actor, session)
    session.refresh_from_db()
    if session.status == "completed":
        flow.approve_stocktake(actor, session)
    flow.apply_stocktake_adjustments(actor, session)
    return product, line


def row(product):
    p = InventoryProduct.objects.get(pk=product.pk)
    return p.available_quantity, p.reserved_quantity, p.total_quantity


def test_counting_exactly_what_is_on_the_shelf_changes_nothing_while_units_are_reserved():
    product, line = counted("flend-st-exact", 5, total_quantity=5, available_quantity=3, reserved_quantity=2)
    assert (line.expected_quantity, line.variance_quantity) == (5, 0)
    assert row(product) == (3, 2, 5)  # the reserved units are not counted a second time


def test_a_real_surplus_is_added_to_available_only():
    product, line = counted("flend-st-surplus", 7, total_quantity=5, available_quantity=3, reserved_quantity=2)
    assert (line.expected_quantity, line.variance_quantity) == (5, 2)
    assert row(product) == (5, 2, 7)


def test_a_real_shortfall_is_taken_from_available_only():
    product, line = counted("flend-st-short", 4, total_quantity=5, available_quantity=3, reserved_quantity=2)
    assert (line.expected_quantity, line.variance_quantity) == (5, -1)
    assert row(product) == (2, 2, 4)


def test_a_shortfall_larger_than_available_is_refused_and_changes_nothing():
    product, line = counted("flend-st-over", 1, total_quantity=5, available_quantity=3, reserved_quantity=2)
    assert StocktakeLine.objects.count() == 1
    assert row(product) == (3, 2, 5)
    assert not line.stocktake.ledger_entries.exists()
    assert AuditLog.objects.get(action="stocktake.adjustments_applied", target_id=str(line.stocktake_id)).meta == {
        "skipped_lines": [{"line_id": line.pk, "code": "stock_unavailable",
                           "reason": "Stocktake adjustment exceeds the stock that can be changed."}],
    }
