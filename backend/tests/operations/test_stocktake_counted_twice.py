"""screens-02a-r3 F2: one item counted in two places never lowers its stock."""
from types import SimpleNamespace

import pytest

from apps.operations import services
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.services_stocktake_helpers import (
    StocktakeLineSkipped,
    _counted_twice,
    _refuse_counted_twice,
    _second_count_refusal,
)
from tests.return_helpers import authenticated_client
from tests.test_stocktake_scan import _setup_stocktake_scan


def _line(pk, product_id=1, condition="available", asset_id=None):
    return SimpleNamespace(pk=pk, product_id=product_id, condition=condition, asset_id=asset_id,
                           product=SimpleNamespace(name="Clamp"))


def test_every_line_of_an_item_counted_twice_is_skipped_by_name():
    lines = [_line(1), _line(2), _line(3, condition="damaged"), _line(4, product_id=2),
             _line(5, product_id=None, asset_id=8), _line(6, product_id=None, asset_id=9)]
    twice = _counted_twice(lines)
    assert twice == {1, 2}
    with pytest.raises(StocktakeLineSkipped, match="Clamp was counted more than once") as skipped:
        _refuse_counted_twice(lines[0], twice)
    assert skipped.value.code == "counted_twice"
    _refuse_counted_twice(lines[2], twice)


def test_the_refusal_names_the_container_when_there_is_one():
    detail = _second_count_refusal("Box A").detail
    assert detail["code"] == "already_counted"
    assert "already counted in Box A" in detail["detail"] and "total for all places" in detail["detail"]
    assert "already counted." in _second_count_refusal().detail["detail"]


@pytest.mark.django_db
@pytest.mark.parametrize("first_in_box", [True, False])
def test_a_second_line_in_another_container_is_refused(first_in_box):
    data = _setup_stocktake_scan()
    data["product"].box = data["box"]
    data["product"].save(update_fields=["box"])
    client = authenticated_client(data["manager"])
    url = f"/api/v1/admin/stocktakes/{data['stocktake'].id}/count-lines"
    in_box = {"product_id": data["product"].id, "container_id": data["box"].id, "counted_quantity": 3}
    loose = {"product_id": data["product"].id, "counted_quantity": 2}
    first, second = (in_box, loose) if first_in_box else (loose, in_box)

    assert client.post(url, first, format="json").status_code == 201
    refused = client.post(url, second, format="json")
    assert refused.status_code == 400
    assert ("Stocktake Tote" in str(refused.json())) is first_in_box
    assert data["stocktake"].lines.count() == 1
    assert client.post(url, {**second, "condition": "damaged"}, format="json").status_code == 201


@pytest.mark.django_db
def test_an_older_count_with_both_lines_leaves_the_stock_alone():
    data = _setup_stocktake_scan()
    product, stocktake = data["product"], data["stocktake"]
    product.box = data["box"]
    product.save(update_fields=["box"])
    lines = [StocktakeLine.objects.create(
        stocktake=stocktake, product=product, container=container, expected_quantity=5, counted_quantity=counted,
        variance_quantity=counted - 5, condition="available",
    ) for container, counted in ((data["box"], 3), (None, 2))]
    StocktakeSession.objects.filter(pk=stocktake.pk).update(status=StocktakeSession.Status.APPROVED)

    applied = services.apply_stocktake_adjustments(data["manager"], stocktake)
    product.refresh_from_db()
    assert product.available_quantity == 5
    assert [(row["line_id"], row["code"]) for row in applied.skipped_lines] == [(line.pk, "counted_twice") for line in lines]
