"""Stocktake commands x real statuses, preserving typed-refusal requirements."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.operations.models import StocktakeLedgerEntry, StocktakeLine, StocktakeSession
from tests.census.adapters.d10_factory import prepare, seeded_world
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]
RULES = {
    "stocktake-count-lines": ({"draft", "counting"}, None, 201, "stocktake.line_counted"),
    "stocktake-complete": ({"counting"}, "completed", 200, "stocktake.completed"),
    "stocktake-approve": ({"completed"}, "approved", 200, "stocktake.approved"),
    "stocktake-apply-adjustments": ({"approved"}, "applied", 200, "stocktake.adjustments_applied"),
}
DEFECTS = {
    "stocktake-count-lines": "CENSUS-D10-3: Invalid stocktake states return an untyped validation array",
    "stocktake-complete": "CENSUS-D10-3: Invalid stocktake states return an untyped validation array",
    "stocktake-approve": "CENSUS-D10-3: Invalid stocktake states return an untyped validation array",
    "stocktake-apply-adjustments": "CENSUS-D10-3: Invalid stocktake states return an untyped validation array",
}


def parameters():
    for operation, (allowed, *_rest) in RULES.items():
        for status in choices(StocktakeSession):
            yield pytest.param(operation, status, id=operation + "-" + status)


@pytest.fixture(params=[False, True], ids=["web", "native"])
def stocktake_world(request, db):
    return seeded_world(request.param)


@pytest.mark.parametrize("operation,status", list(parameters()))
def test_stocktake_operations_from_every_real_state(stocktake_world, operation, status):
    w = stocktake_world
    row, product = w.objects["stocktake"], w.objects["product"]
    allowed, destination, http_status, action = RULES[operation]
    StocktakeSession.objects.filter(pk=row.pk).update(
        status=status, variance_threshold=0, approval_required=True, started_by=None)
    if operation != "stocktake-count-lines":
        StocktakeLine.objects.create(stocktake=row, product=product,
            expected_quantity=10, counted_quantity=8, variance_quantity=-2)
    values = {"product_id": product.pk, "counted_quantity": 8} if operation == "stocktake-count-lines" else {}
    case = prepare(w, reverse(operation, args=[row.pk]), values=values)
    # Decision 581: no input is an asserted classification, never a state exemption.
    assert case.input_kind == ("fields" if operation == "stocktake-count-lines" else "no_input")
    before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
    response = case.send()
    if status not in allowed:
        # Effects are checked before the known failing response assertion.
        assert snapshot(authenticated_read=True) == before
        assert AuditLog.objects.count() == audits
        assert response_pair(response) == (409, "invalid_transition")
        return
    assert response_pair(response) == (http_status, None)
    row.refresh_from_db()
    assert row.status == (destination or status)
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [action]
    if operation == "stocktake-apply-adjustments":
        product.refresh_from_db()
        assert (product.total_quantity, product.available_quantity) == (8, 8)
        assert list(StocktakeLedgerEntry.objects.filter(stocktake=row).values_list("bucket", "delta")) == [("available", -2)]
    elif operation == "stocktake-count-lines":
        assert list(row.lines.values_list("expected_quantity", "counted_quantity", "variance_quantity")) == [(10, 8, -2)]
