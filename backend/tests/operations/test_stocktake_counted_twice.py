"""screens-02a-r3 F2: one item counted in two places never lowers its stock."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.operations import services
from apps.operations import services_stocktake_helpers as helpers
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.serializers_stocktake import StocktakeDetailSerializer
from apps.operations.services_stocktake_helpers import (
    StocktakeLineSkipped,
    _counted_twice,
    _lines_not_applied,
    _refuse_counted_twice,
    _second_count_refusal,
)
from tests.return_helpers import authenticated_client, make_member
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


def test_an_applied_count_names_the_lines_that_changed_nothing():
    lines = [_line(1), _line(2), _line(3, product_id=2), _line(4, product_id=3), _line(5, product_id=4)]
    for line, variance in zip(lines, (0, -8, 0, -1, -1)):
        line.variance_quantity = variance
    # 1 and 2 count one item twice, 3 had no difference, 4 was applied, 5 was out of date.
    assert _lines_not_applied(lines, {4}) == [1, 2, 5]


@pytest.mark.parametrize("status, listed", [("applied", [2]), ("approved", [])])
def test_the_count_lists_skipped_lines_only_once_it_is_applied(status, listed):
    lines = [_line(1), _line(2, product_id=2)]
    for line in lines:
        line.variance_quantity = -1
    stocktake = SimpleNamespace(
        status=status, lines=SimpleNamespace(all=lambda: lines),
        ledger_entries=SimpleNamespace(values_list=lambda *names, flat: [1]))
    assert StocktakeDetailSerializer().get_not_applied_lines(stocktake) == listed


class _Rows(list):
    """Enough of a queryset for the duplicate check; `asked` keeps every filter."""

    def __init__(self, rows=()):
        super().__init__(rows)
        self.asked = {}

    def filter(self, **wanted):
        self.asked.update(wanted)
        return self

    def order_by(self, *_fields):
        return self

    def first(self):
        return self[0] if self else None

    def values_list(self, *_fields, flat):
        return self


@pytest.mark.parametrize("visible, words", [(["Box A"], "already counted in Box A"), ([], "already counted\\.")])
def test_a_second_line_is_looked_for_in_every_container(monkeypatch, visible, words):
    counted = _Rows([SimpleNamespace(container_id=5)])
    monkeypatch.setattr(helpers, "StocktakeLine", SimpleNamespace(objects=counted))
    monkeypatch.setattr(helpers, "Box", SimpleNamespace(objects=_Rows()))
    monkeypatch.setattr(helpers.rbac, "scope_by_action", lambda *_args, **_more: _Rows(visible))
    with pytest.raises(ValidationError, match=words):
        helpers._reject_duplicate_line("actor", "count", "clamp", None, "available")
    assert counted.asked == {"stocktake": "count", "product": "clamp", "condition": "available"}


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

    applied = services.apply_stocktake_adjustments(make_member("counted-twice-approver", data["makerspace"]), stocktake)
    product.refresh_from_db()
    assert product.available_quantity == 5
    assert [(row["line_id"], row["code"]) for row in applied.skipped_lines] == [(line.pk, "counted_twice") for line in lines]
    shown = authenticated_client(data["manager"]).get(f"/api/v1/admin/stocktakes/{stocktake.pk}").json()
    assert shown["not_applied_lines"] == [line.pk for line in lines]


@pytest.mark.django_db
def test_an_ordinary_applied_count_lists_no_line_as_not_applied():
    data = _setup_stocktake_scan()
    client = authenticated_client(data["manager"])
    url = f"/api/v1/admin/stocktakes/{data['stocktake'].pk}"
    assert client.post(f"{url}/count-lines", {"product_id": data["product"].pk, "counted_quantity": 3}, format="json").status_code == 201
    assert client.get(url).json()["not_applied_lines"] == []
    StocktakeSession.objects.filter(pk=data["stocktake"].pk).update(status=StocktakeSession.Status.APPROVED)
    services.apply_stocktake_adjustments(make_member("ordinary-approver", data["makerspace"]), data["stocktake"])
    assert client.get(url).json()["not_applied_lines"] == []
