"""Independent exact decoder oracles for generated nested HTTP specifications."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from rest_framework import serializers as s

from tests.census.adapters.d09_crud import field_codes
from tests.census.generated_contracts_census_D09 import fields
from tests.census.generated_corpus_census_D09 import corpus
from tests.census.generated_source_census_D11 import SourceGap

pytestmark = pytest.mark.area_api_contract


class Input(s.Serializer):
    name = s.CharField(max_length=30)
    labels = s.ListField(child=s.DictField(child=s.CharField(max_length=40)), min_length=2)
    flags = s.DictField(child=s.BooleanField())


def specs():
    root = Input(data={"name": "Control", "labels": [{"d09": "seed"}, {"d09": "seed"}],
                       "flags": {"d09": False}}, partial=True)
    assert root.is_valid() is True
    return root, {probe.label: probe for probe in corpus(root, transport="browser", world=SimpleNamespace(objects={}))}


def test_nested_type_null_text_and_key_probes_keep_exact_paths_and_codes():
    _root, probes = specs()
    assert probes["type:0:labels[0][d09]"].errors == {"labels": {0: {"d09": ["invalid"]}}}
    assert probes["null:labels[0][d09]"].errors == {"labels": {0: {"d09": ["null"]}}}
    assert probes["text:megabyte:labels[0][d09]"].errors == {"labels": {0: {"d09": ["max_length"]}}}
    assert probes["text:nul:labels[0][d09]"].errors == {"labels": {0: {"d09": ["null_characters_not_allowed"]}}}
    assert probes["text:unicode:labels[0][d09]"].errors is None
    assert probes["text:unicode:flags[d09]"].errors == {"flags": {"d09": ["invalid"]}}
    assert probes["key:flags:unicode"].errors is None
    assert probes["key:unicode:labels[0]"].errors is None


def test_every_nested_probe_matches_an_independent_complete_serializer_oracle():
    root, probes = specs()
    nested = [probe for key, probe in probes.items() if "[" in key or key.startswith(("collection:", "key:"))]
    assert nested
    for probe in nested:
        body = {**deepcopy(root.initial_data), **deepcopy(probe.change)}
        checked = Input(data=body, partial=True)
        if probe.errors is None:
            assert checked.is_valid() is True, (probe.label, checked.errors)
        else:
            with pytest.raises(s.ValidationError) as failure:
                checked.is_valid(raise_exception=True)
            assert (failure.value.status_code, field_codes(failure.value.detail)) == (400, probe.errors), probe.label
    assert root.initial_data == {"name": "Control", "labels": [{"d09": "seed"}, {"d09": "seed"}],
                                 "flags": {"d09": False}}


def test_new_collection_children_reenroll_and_unreviewed_decoders_still_fail():
    assert tuple(fields(Input).fields) == ("name", "labels", "flags")
    class Custom(s.CharField):
        pass
    class Changed(s.Serializer):
        labels = s.ListField(child=Custom())
    with pytest.raises(SourceGap, match="complete HTTP oracle"):
        fields(Changed)
    class Untyped(s.Serializer):
        labels = s.DictField()
    with pytest.raises(SourceGap, match="complete HTTP oracle"):
        fields(Untyped)


def test_zero_maximum_list_has_no_fabricated_child_positions():
    class Empty(s.Serializer):
        labels = s.ListField(child=s.CharField(), max_length=0)
    root = Empty(data={"labels": []})
    assert root.is_valid() is True
    probes = tuple(corpus(root, transport="native", world=SimpleNamespace(objects={})))
    assert [probe.change for probe in probes if probe.label.startswith("collection:")] == [{"labels": []}]
    assert [probe.label for probe in probes if "[0]" in probe.label] == []


def test_every_generated_probe_has_its_own_identity():
    _root, probes = specs()
    root = Input(data={"name": "Control", "labels": [{"d09": "seed"}, {"d09": "seed"}], "flags": {}}, partial=True)
    assert root.is_valid() is True
    sequence = tuple(corpus(root, transport="native", world=SimpleNamespace(objects={})))
    assert len(probes) == len(sequence) == len({probe.label for probe in sequence})
