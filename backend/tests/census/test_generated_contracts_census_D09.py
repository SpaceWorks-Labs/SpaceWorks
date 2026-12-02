"""Reject false field/root contracts and protect whole-row/sibling projections."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework import serializers as s

from apps.inventory.models import Category
from tests.census.generated_contracts_census_D09 import fields
from tests.census.generated_corpus_census_D09 import corpus
from tests.census.generated_effects_census_D09 import assert_rows
from tests.census.generated_source_census_D11 import SourceGap

pytestmark = pytest.mark.area_api_contract


class Input(s.Serializer):
    name = s.CharField(max_length=30)
    mode = s.ChoiceField(choices=["one", "two"])
    optional = s.IntegerField(required=False, allow_null=True)
    id = s.IntegerField(read_only=True)


def test_every_field_type_null_omission_enum_and_read_only_input_has_a_named_probe():
    checked = Input(data={"name": "Control", "mode": "one"}, partial=True)
    assert checked.is_valid() is True
    specs = {probe.label: probe for probe in corpus(checked, transport="browser")}
    assert specs["text:name:megabyte"].errors == {"name": ["max_length"]}
    assert specs["text:name:nul"].errors == {"name": ["null_characters_not_allowed"]}
    assert specs["type:mode:2"].errors == {"mode": ["invalid_choice"]}
    assert specs["null:mode"].errors == {"mode": ["null"]}
    assert specs["null:optional"].errors is None
    assert specs["omitted:mode"].errors is None
    assert specs["read-only:id"].change.keys() == {"id"}
    assert {probe.label.split(":", 1)[0] for probe in specs.values()} == {
        "baseline", "root", "wire", "type", "null", "omitted", "text", "read-only", "unknown", "deep"}


def test_a_new_nested_field_or_custom_root_cannot_inherit_scalar_http_credit():
    class Nested(s.Serializer):
        child = Input()
    class Custom(Input):
        def to_internal_value(self, value):
            return super().to_internal_value(value)
    with pytest.raises(SourceGap, match="complete HTTP oracle"):
        fields(Nested)
    with pytest.raises(SourceGap, match="custom root decoder"):
        fields(Custom)


def test_accepted_noop_and_changed_text_require_exact_target_siblings_and_unsubmitted_columns():
    now = timezone.now()
    baseline = {"id": 7, "name": "Old", "slug": "kept", "updated_at": now, "created_at": now}
    sibling = {**baseline, "id": 8, "name": "Sibling"}
    before = {7: baseline, 8: sibling}
    plan = SimpleNamespace(model=Category)
    case = SimpleNamespace(target=SimpleNamespace(pk=7), expected={"name": "Old"})
    assert assert_rows(plan, case, before, deepcopy(before), now, now) == 7
    case.expected = {"name": "New"}
    after = {7: {**baseline, "name": "New"}, 8: sibling}
    assert assert_rows(plan, case, before, after, now, now) == 7
    for broken in ({7: after[7]}, {7: {**after[7], "slug": "injected"}, 8: sibling},
                   {7: after[7], 8: {**sibling, "name": "changed"}}):
        with pytest.raises(AssertionError):
            assert_rows(plan, case, before, broken, now, now)
