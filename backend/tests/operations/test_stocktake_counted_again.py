"""screens-02a-r5 F5: "count again" goes once a newer applied count settled the item, with the day of that count."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from apps.operations import services
from apps.operations import services_stocktake_recounted as recounted
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.services_stocktake_recounted import _settled_by, lines_counted_again
from tests.return_helpers import authenticated_client, make_member
from tests.test_stocktake_scan import _setup_stocktake_scan


def _line(pk, product_id=1, condition="available", asset_id=None, variance=-1):
    return SimpleNamespace(pk=pk, product_id=product_id, condition=condition, asset_id=asset_id, variance_quantity=variance)


@pytest.mark.parametrize("old, sessions, changed, settled", [
    (_line(5), [[_line(9)]], {9}, 9),
    (_line(5), [[_line(9, variance=0)]], set(), 9),
    (_line(5), [[_line(9)]], set(), None),                       # out of date there too
    (_line(5), [[_line(9), _line(10)]], set(), None),            # counted twice there too
    (_line(5), [[_line(3)]], {3}, None),                         # counted before this line
    (_line(5), [[_line(9, condition="damaged")]], {9}, None),
    (_line(5), [[_line(9, product_id=2)]], {9}, None),
    (_line(5), [[_line(9)], [_line(12)]], {9, 12}, 12),          # the newest count is named
    (_line(5, None, asset_id=8), [[_line(9, None, "damaged", 8)]], {9}, 9),
    (_line(5, None, asset_id=8), [[_line(9, None, asset_id=7)]], {9}, None),
])
def test_only_a_newer_count_that_was_applied_settles_a_line(old, sessions, changed, settled):
    assert getattr(_settled_by(old, sessions, changed), "pk", None) == settled


def test_a_count_with_every_line_applied_asks_nothing():
    assert lines_counted_again(None, []) == []


class _Rows(list):
    """Enough of a queryset for the lookup; `asked` keeps the plain filters."""

    asked = {}

    def filter(self, *_conditions, **wanted):
        self.asked = {**self.asked, **wanted}
        return self

    def exclude(self, **_unwanted):
        return self

    select_related = order_by = lambda self, *_fields: self

    def values_list(self, *_fields, flat):
        return self


def test_the_lookup_stays_in_the_space_and_names_the_day_of_the_new_count(monkeypatch):
    day = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    newer = _line(9)
    newer.stocktake_id, newer.stocktake = 2, SimpleNamespace(completed_at=day, started_at=None)
    found = _Rows([newer])
    monkeypatch.setattr(recounted, "StocktakeLine", SimpleNamespace(objects=found))
    monkeypatch.setattr(recounted, "StocktakeLedgerEntry", SimpleNamespace(objects=_Rows([9])))
    old = SimpleNamespace(pk=1, makerspace_id=7, lines=SimpleNamespace(all=lambda: [_line(5), _line(6, product_id=2)]))
    assert lines_counted_again(old, [5, 6]) == [{"line_id": 5, "counted_at": day}]
    assert found.asked == {"stocktake__makerspace_id": 7, "stocktake__status": "applied"}


@pytest.mark.django_db
def test_the_old_count_names_the_new_one_after_it_was_applied():
    data = _setup_stocktake_scan()
    product, space = data["product"], data["makerspace"]
    approver = make_member("counted-again-approver", space)
    client = authenticated_client(data["manager"])

    def count(stocktake, expected, counted):
        line = StocktakeLine.objects.create(stocktake=stocktake, product=product, expected_quantity=expected,
                                            counted_quantity=counted, variance_quantity=counted - expected)
        StocktakeSession.objects.filter(pk=stocktake.pk).update(
            status=StocktakeSession.Status.APPROVED, completed_at=datetime(2026, 12, 20, 12, tzinfo=timezone.utc))
        return line

    old = count(data["stocktake"], 7, 6)  # the records say 5, so this line is out of date
    services.apply_stocktake_adjustments(approver, data["stocktake"])
    url = f"/api/v1/admin/stocktakes/{data['stocktake'].pk}"
    shown = client.get(url).json()
    assert (shown["not_applied_lines"], shown["counted_again"]) == ([old.pk], [])

    newer = StocktakeSession.objects.create(makerspace=space, started_by=data["manager"])
    count(newer, 5, 4)
    assert client.get(url).json()["counted_again"] == []
    services.apply_stocktake_adjustments(approver, newer)
    shown = client.get(url).json()
    assert shown["not_applied_lines"] == [old.pk]
    assert shown["counted_again"] == [{"line_id": old.pk, "counted_at": "2026-12-20T12:00:00Z"}]
