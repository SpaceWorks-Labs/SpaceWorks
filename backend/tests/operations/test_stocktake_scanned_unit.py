"""screens-02a F1: a unit scanned in a count can never be written off by applying that count."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.inventory.models import InventoryAsset
from apps.operations import services
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.serializers import StocktakeLineInputSerializer, StocktakeLineSerializer
from apps.operations.services_stocktake_helpers import (
    StocktakeLineSkipped,
    _asset_count,
    _refuse_scanned_unit_as_lost,
    _validate_line_fresh,
)
from tests.return_helpers import authenticated_client, make_member
from tests.test_stocktake_scan import _setup_stocktake_scan


def _line(counted, condition="available"):
    return StocktakeLine(counted_quantity=counted, condition=condition)


@pytest.mark.parametrize("counted, condition", [(0, "available"), (0, "damaged"), (1, "lost")])
def test_a_scanned_unit_is_refused_as_a_loss(counted, condition):
    with pytest.raises(ValidationError) as refused:
        _refuse_scanned_unit_as_lost(_line(counted, condition))
    assert refused.value.detail["code"] == "scanned_unit_not_lost"


@pytest.mark.parametrize("condition", ["available", "damaged"])
def test_a_scanned_unit_counted_as_here_is_accepted(condition):
    _refuse_scanned_unit_as_lost(_line(1, condition))


def test_scanned_is_optional_and_off_for_older_clients():
    serializer = StocktakeLineInputSerializer(data={"asset_id": 1, "counted_quantity": 0})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["scanned"] is False


@pytest.mark.django_db
def test_applying_a_count_keeps_the_scanned_unit_in_stock():
    data = _setup_stocktake_scan()
    client = authenticated_client(data["manager"])
    url = f"/api/v1/admin/stocktakes/{data['stocktake'].id}/count-lines"
    body = {"asset_id": data["asset"].id, "scanned": True}

    refused = client.post(url, {**body, "counted_quantity": 0}, format="json")
    assert refused.status_code == 400
    assert not data["stocktake"].lines.exists()

    assert client.post(url, {**body, "counted_quantity": 1}, format="json").status_code == 201
    StocktakeSession.objects.filter(pk=data["stocktake"].pk).update(status=StocktakeSession.Status.APPROVED)
    services.apply_stocktake_adjustments(make_member("scanned-unit-approver", data["makerspace"]), data["stocktake"])
    data["asset"].refresh_from_db()
    assert data["asset"].status == InventoryAsset.Status.AVAILABLE


@pytest.mark.parametrize("status, counted, condition, line", [
    ("damaged", 0, "available", ("damaged", 1)), ("available", 0, "damaged", ("available", 1)),
    ("lost", 0, "available", ("lost", 0)),
    ("damaged", 1, "available", ("available", 0)), ("damaged", 1, "damaged", ("damaged", 1)),
])
def test_a_missing_unit_was_expected_unless_it_was_already_lost(status, counted, condition, line):
    """screens-02a-r2 F5: the condition picked for a missing unit never hides the loss."""
    assert _asset_count(InventoryAsset(status=status), counted, condition) == line


@pytest.mark.parametrize("blind, shown", [(True, "unknown"), (False, "damaged")])
def test_a_blind_count_never_tells_the_recorded_status_of_a_missing_unit(blind, shown):
    line = StocktakeLine(counted_quantity=0, condition="damaged", expected_quantity=1, variance_quantity=-1, asset_id=1)
    line.stocktake = StocktakeSession(blind=blind, status="counting")
    assert StocktakeLineSerializer(line).data["condition"] == shown


@pytest.mark.parametrize("now, skipped", [("damaged", False), ("available", True), ("lost", True)])
def test_a_missing_unit_that_changed_after_the_count_is_counted_again(now, skipped):
    line = StocktakeLine(counted_quantity=0, condition="damaged", expected_quantity=1)
    line.asset = InventoryAsset(pk=1, status=now)
    if not skipped:
        return _validate_line_fresh(line)
    with pytest.raises(StocktakeLineSkipped):
        _validate_line_fresh(line)


def test_a_line_stored_with_the_old_expectation_must_be_counted_again():
    line = StocktakeLine(counted_quantity=0, condition="available", expected_quantity=0)
    line.asset = InventoryAsset(pk=1, status="damaged")
    with pytest.raises(StocktakeLineSkipped) as skipped:
        _validate_line_fresh(line)
    assert skipped.value.code == "stale_count"


@pytest.mark.django_db
def test_a_missing_damaged_unit_needs_a_second_approver():
    data = _setup_stocktake_scan()
    InventoryAsset.objects.filter(pk=data["asset"].pk).update(status=InventoryAsset.Status.DAMAGED)
    StocktakeSession.objects.filter(pk=data["stocktake"].pk).update(
        status=StocktakeSession.Status.COUNTING, variance_threshold=0)
    data["stocktake"].refresh_from_db()

    line = services.add_stocktake_line(
        data["manager"], data["stocktake"], {"asset_id": data["asset"].id, "counted_quantity": 0})

    assert (line.condition, line.expected_quantity, line.variance_quantity) == ("damaged", 1, -1)
    completed = services.complete_stocktake(data["manager"], data["stocktake"])
    assert completed.approval_required
    assert completed.status == StocktakeSession.Status.COMPLETED
