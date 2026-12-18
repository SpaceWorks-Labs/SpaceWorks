"""Declaration-derived witnesses; unsupported authority facts stay named gaps."""
from types import SimpleNamespace

import pytest
from jsonschema import Draft7Validator
from rest_framework import serializers as s

from tests.census.adapters.d09_construction import optional_peer
from tests.census.adapters.d09_documents import candidates
from tests.census.adapters.d09_peers import finite_product
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

pytestmark = pytest.mark.area_api_contract


@pytest.mark.parametrize("schema,expected", [
    ({"type": "integer", "maximum": -2}, [0, 1, -1, -2, -3]),
    ({"type": "number", "minimum": -0.5, "maximum": -0.1, "multipleOf": 0.1}, None),
    ({"type": ["null", "string"], "maxLength": 0}, [None, ""]),
    ({"type": "array", "minItems": 2, "maxItems": 2,
      "items": [{"const": "review"}, {"const": 3}]}, [["review", 3]]),
])
def test_grammar_constructs_actual_bound_nullable_and_tuple_witnesses(schema, expected):
    values = candidates(schema)
    assert values
    assert all(Draft7Validator(schema).is_valid(value) for value in values)
    if expected is not None:
        assert values == [value for value in expected if Draft7Validator(schema).is_valid(value)]


def test_local_reference_and_object_intersection_keep_every_original_constraint():
    schema = {"definitions": {"text/key": {"type": "string", "enum": ["accepted"]}}, "allOf": [
        {"type": "object", "required": ["name"], "properties": {"name": {"$ref": "#/definitions/text~1key"}}},
        {"type": "object", "required": ["count"], "properties": {"count": {"const": 2}}}]}
    values = candidates(schema)
    assert values == [{"name": "accepted", "count": 2}]
    assert all(Draft7Validator(schema).is_valid(value) for value in values)


@pytest.mark.parametrize("schema,reason", [
    ({"$ref": "https://example.com/schema"}, "external JSON reference"),
    ({"definitions": {"loop": {"$ref": "#/definitions/loop"}}, "$ref": "#/definitions/loop"}, "recursive JSON reference"),
    ({"$ref": "#/definitions/missing"}, "unresolved local JSON reference"),
    ({"allOf": [{"type": "integer"}, {"type": "string"}]}, "nonobject allOf"),
])
def test_unavailable_reference_or_intersection_never_becomes_an_empty_witness(schema, reason):
    with pytest.raises(UnsupportedAdapter, match=reason):
        candidates(schema)


def test_wide_later_choices_do_not_starve_the_first_declared_peer():
    values = list(finite_product([[False, True], list(range(100))]))
    assert len(values) == 64
    assert values[:3] == [(False, 0), (False, 1), (True, 0)]
    assert len(set(values)) == 64
    assert {first for first, _last in values} == {False, True}


class TwoPeers(s.Serializer):
    mode = s.ChoiceField(choices=["paired"])
    first = s.BooleanField(required=False)
    second = s.BooleanField(required=False)

    def validate(self, attrs):
        if "first" not in attrs or "second" not in attrs:
            raise s.ValidationError("Both declared peers are required.", code="invalid")
        return attrs


def test_two_optional_peers_are_added_together_without_replacing_supplied_facts():
    body = {"mode": "paired"}
    checked = TwoPeers(data=body)
    assert checked.is_valid() is False
    built = optional_peer(TwoPeers, SimpleNamespace(objects={}), {"partial": False, "context": {}},
                          body, checked.errors)
    assert built is not None
    value, validator = built
    assert value == {"mode": "paired", "first": False, "second": False}
    assert body == {"mode": "paired"}
    assert validator.partial is False and validator.is_valid() is True
