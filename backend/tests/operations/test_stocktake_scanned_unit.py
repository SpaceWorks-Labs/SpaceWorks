"""screens-02a F1: a unit scanned in a count can never be written off by applying that count."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.inventory.models import InventoryAsset
from apps.operations import services
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.serializers import StocktakeLineInputSerializer
from apps.operations.services_stocktake_helpers import _refuse_scanned_unit_as_lost
from tests.return_helpers import authenticated_client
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
    services.apply_stocktake_adjustments(data["manager"], data["stocktake"])
    data["asset"].refresh_from_db()
    assert data["asset"].status == InventoryAsset.Status.AVAILABLE
