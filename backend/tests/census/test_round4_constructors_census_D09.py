"""Round 4 controls: keyed nested routes bind one seeded row; cross-field codes come from the decoder."""
from types import SimpleNamespace

import pytest
from rest_framework import serializers as s
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d09_crud import field_codes
from tests.census.adapters.d09_factory import seeded_row_binding

pytestmark = pytest.mark.area_api_contract


def row(model_name, pk, **extra):
    return SimpleNamespace(_meta=SimpleNamespace(model_name=model_name), pk=pk, **extra)


class Review:
    pass


def operation(**attributes):
    cls = type("View", (), attributes)
    return SimpleNamespace(callback=SimpleNamespace(cls=cls))


@pytest.mark.parametrize("name", ["review", "review_id", "review_pk"])
def test_kwarg_naming_a_model_binds_the_single_seeded_row(name):
    world = SimpleNamespace(objects={"a": row("review", 7), "b": row("product", 9)})
    found, lookup = seeded_row_binding(operation(), world, name)
    assert (found.pk, lookup) == (7, "pk")


def test_view_lookup_kwarg_binds_its_model_row_through_the_declared_lookup_field():
    seeded = row("profile", 4, slug="d09-profile")
    meta = SimpleNamespace(model=type(seeded))
    cls = operation(lookup_field="slug", lookup_url_kwarg="profile_slug",
                    serializer_class=SimpleNamespace(Meta=meta))
    world = SimpleNamespace(objects={"x": seeded})
    assert seeded_row_binding(cls, world, "profile_slug") == (seeded, "slug")


def test_ambiguous_or_absent_rows_stay_named_gaps_never_invented_ids():
    two = SimpleNamespace(objects={"a": row("review", 1), "b": row("review", 2)})
    assert seeded_row_binding(operation(), two, "review") == (None, None)
    assert seeded_row_binding(operation(), SimpleNamespace(objects={}), "review") == (None, None)
    same = row("review", 1)
    assert seeded_row_binding(operation(), SimpleNamespace(objects={"a": same, "b": same}), "review")[0] is same


class Window(s.Serializer):
    start = s.IntegerField()
    end = s.IntegerField()

    def validate(self, attrs):
        if attrs["end"] <= attrs["start"]:
            raise ValidationError({"end": ["bad"]}, code="window")
        return attrs


def test_cross_field_refusal_has_a_typed_code_tree_comparable_with_wire_errors():
    checked = Window(data={"start": 5, "end": 1})
    with pytest.raises(ValidationError) as caught:
        checked.is_valid(raise_exception=True)
    codes = caught.value.get_codes()
    assert codes == {"end": ["window"]}
    # The wire body carries ErrorDetail; field_codes reduces it to the same tree.
    assert field_codes(checked.errors) == codes
