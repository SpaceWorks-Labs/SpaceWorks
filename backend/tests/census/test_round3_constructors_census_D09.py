"""Nested collections and fair alternatives preserve full object validation."""
from types import SimpleNamespace

import pytest
from jsonschema import Draft7Validator
from rest_framework import serializers as s

from tests.census.adapters.d09_construction import bodies, field_candidates, optional_peer, validated
from tests.census.adapters.d09_documents import candidates
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

pytestmark = pytest.mark.area_api_contract
WORLD = SimpleNamespace(objects={})


def distinct(values):
    if len(set(values)) != len(values):
        raise s.ValidationError("Distinct entries required", code="invalid")


class DistinctInput(s.Serializer):
    colours = s.ListField(child=s.ChoiceField(choices=["red", "blue"]),
                         min_length=2, max_length=2, validators=[distinct])


def test_collection_fallback_constructs_distinct_children_with_the_actual_validator():
    body, checked = validated(DistinctInput, WORLD, {"partial": False, "context": {}}, {},
                              SimpleNamespace(key="D09 distinct collection"))
    assert body == {"colours": ["red", "blue"]}
    assert checked.partial is False and checked.is_valid() is True
    invalid = DistinctInput(data={"colours": ["red", "red"]})
    assert invalid.is_valid() is False
    assert invalid.errors["colours"][0].code == "invalid"


def test_nonempty_typed_dictionary_and_zero_maximum_list_use_declared_shapes():
    class Input(s.Serializer):
        mapping = s.DictField(child=s.BooleanField(), allow_empty=False)
        empty = s.ListField(child=s.CharField(), max_length=0)
    body, checked = validated(Input, WORLD, {"partial": False, "context": {}}, {},
                              SimpleNamespace(key="D09 typed dictionary"))
    assert body == {"mapping": {"d09": False}, "empty": []}
    assert checked.is_valid() is True


def test_many_serializer_honors_declared_minimum_without_aliasing_child_bodies():
    class Child(s.Serializer):
        mode = s.ChoiceField(choices=["accepted"])
    root = s.ListSerializer(child=Child(), min_length=2, max_length=2)
    values = bodies(root, WORLD)
    assert values == [[{"mode": "accepted"}, {"mode": "accepted"}]]
    values[0][0]["mode"] = "changed"
    assert values[0][1] == {"mode": "accepted"}


def test_custom_dictionary_without_a_key_contract_stays_a_named_gap():
    class Custom(s.DictField):
        pass
    with pytest.raises(UnsupportedAdapter, match="custom dictionary requires"):
        field_candidates(Custom(child=s.CharField(), allow_empty=False), WORLD, "map")


def test_wide_first_optional_field_cannot_starve_a_later_pair_of_required_peers():
    class Input(s.Serializer):
        mode = s.ChoiceField(choices=["paired"])
        noise = s.ChoiceField(choices=list(range(100)), required=False)
        first = s.BooleanField(required=False)
        second = s.BooleanField(required=False)

        def validate(self, attrs):
            if "noise" in attrs or "first" not in attrs or "second" not in attrs:
                raise s.ValidationError("Give the two peers", code="invalid")
            return attrs

    original = {"mode": "paired"}
    rejected = Input(data=original)
    assert rejected.is_valid() is False
    result = optional_peer(Input, WORLD, {"partial": False, "context": {}}, original, rejected.errors)
    assert result is not None
    body, checked = result
    assert body == {"mode": "paired", "first": False, "second": False}
    assert original == {"mode": "paired"} and checked.partial is False


def test_optional_document_peer_is_not_starved_by_sixty_four_required_combinations():
    schema = {"type": "object", "required": ["mode"], "properties": {
        "mode": {"type": "integer", "enum": list(range(100))}, "peer": {"const": True}}}
    values = candidates(schema)
    assert len(values) == 64
    assert {"mode": 0, "peer": True} in values
    assert all(Draft7Validator(schema).is_valid(value) for value in values)


def test_union_construction_uses_valid_branches_without_claiming_exhaustive_variant_proof():
    # The unconstructible alternative must also be disjoint from the valid one: an unknown string
    # format accepts every string, so a string branch would make "accepted" match two oneOf branches.
    unavailable = {"type": "object", "required": ["id"],
                   "properties": {"id": {"type": "string", "format": "domain-proof"}}}
    schema = {"oneOf": [unavailable, {"const": "accepted"}]}
    assert candidates(schema) == ["accepted"]
    with pytest.raises(UnsupportedAdapter, match="no constructible oneOf branch"):
        candidates({"oneOf": [unavailable]})
