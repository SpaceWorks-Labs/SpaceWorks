"""Factory preconditions fail as harness gaps before any state command is sent."""
import pytest
from django.urls import reverse

from tests.census.adapters.d10_factory import AdapterGap, prepare, seeded_world
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_api_contract]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("targets", ["missing", "both"])
def test_factory_refuses_invalid_stocktake_target_world_without_dispatch(native, targets):
    w = seeded_world(native)
    url = reverse("stocktake-count-lines", args=[w.objects["stocktake"].pk])
    values = {"counted_quantity": 8}
    if targets == "both":
        values.update(product_id=w.objects["product"].pk, asset_id=w.objects["product"].pk)
    before = snapshot()
    with pytest.raises(AdapterGap) as failure:
        prepare(w, url, values=values)
    assert str(failure.value) == (
        f"POST {url}: domain values required: {{'non_field_errors': ['invalid']}}")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["stocktake-complete", "stocktake-approve", "stocktake-apply-adjustments"])
def test_empty_schema_is_classified_and_cannot_silently_accept_new_fields(native, operation):
    w = seeded_world(native)
    url = reverse(operation, args=[w.objects["stocktake"].pk])
    before = snapshot()
    case = prepare(w, url)
    assert (case.input_kind, case.body) == ("no_input", None)
    assert case.serializer.is_valid() is True
    assert dict(case.serializer.fields) == {}
    assert snapshot() == before
    with pytest.raises(AdapterGap) as failure:
        prepare(w, url, values={"unexpected": True})
    assert str(failure.value) == f"POST {url}: empty input schema received input"
    assert snapshot() == before
