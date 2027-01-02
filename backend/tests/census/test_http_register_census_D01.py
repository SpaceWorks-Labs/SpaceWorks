"""D01, without a database: every HTTP row is the live contract, and every row is really run by a test module."""
from importlib import import_module
import inspect

import pytest
from rest_framework import serializers as s

from tests.census.adapters.d01_classification import classify
from tests.census.http_proof_census_D01 import SENTINEL, borrowed
from tests.census.http_rows_people_census_D01 import GROUPS, ROWS
from tests.census.http_rows_spec_census_D01 import Use, accepted, codes, describe, refused, writable
from tests.census.input_inventory_census_D09 import instantiate, operations
from tests.census.test_http_signed_census_D01 import SIGNED

BUILT_IN = {"settings", "monkeypatch", "django_capture_on_commit_callbacks"}
OPERATIONS = {}
for operation in operations():
    name = operation.key.partition("[")[2].partition(";")[0]
    if (name, operation.method) in ROWS or (name, operation.method) in SIGNED:
        OPERATIONS.setdefault((name, operation.method), []).append(operation)
every_row = pytest.mark.parametrize("row", ROWS.values(), ids=lambda row: f"{row.name}-{row.method}")


def serializers_of(row):
    return [instantiate(variant) for _name, variant in classify(OPERATIONS[row.name, row.method][0]).variants]


def test_each_row_names_exactly_one_live_route():
    assert set(OPERATIONS) == set(ROWS) | set(SIGNED)
    assert all(len(found) == 1 for found in OPERATIONS.values())


def test_each_row_is_run_by_its_test_module():
    for group, rows in GROUPS.items():
        module = import_module(f"tests.census.test_http_rows_{group}_census_D01")
        assert module.ROWS is rows, group
        for row in rows:
            _file, test = borrowed(row)
            for name in inspect.signature(test).parameters:
                value = row.args.get(name, Use(name))
                assert not isinstance(value, Use) or value.fixture in BUILT_IN or hasattr(module, value.fixture), (
                    row.name, name, "is no value and no fixture of", module.__name__)


@every_row
def test_the_live_serializer_has_exactly_the_fields_and_limits_of_the_row(row):
    live = serializers_of(row)
    assert live, row.name
    for root in live:
        assert {name: describe(field) for name, field in writable(root).items()} == row.fields


@every_row
def test_every_field_takes_its_borders_and_refuses_the_value_next_to_them(row):
    for root in serializers_of(row):
        for name, contract in row.fields.items():
            field = root.fields[name]
            for value in accepted(contract):
                field.run_validation(value)
            for value, code in refused(contract):
                with pytest.raises(s.ValidationError) as failure:
                    field.run_validation(value)
                assert code in codes(failure.value.detail), (row.name, name, str(value)[:80], failure.value.detail)


@every_row
def test_an_unknown_field_and_a_body_that_is_no_object_are_answered_as_the_row_says(row):
    for root in serializers_of(row):
        if row.only_extra:
            continue  # the row's own cases cover it over HTTP
        sent = instantiate(root, data={SENTINEL: True})
        assert (SENTINEL in ({} if sent.is_valid() else sent.errors)) is row.unknown, row.name
        if row.query is None:
            listed = instantiate(root, data=[1])
            assert not listed.is_valid() and "non_field_errors" in listed.errors, (row.name, listed.errors)
