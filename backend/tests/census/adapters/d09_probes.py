"""One decoder corpus for schema discovery AND runtime factory adapters (576).

These are isolated decoder assertions, not authenticated persistence proof.
The real serializer context and every field/object validator remain intact.
"""
import json
from datetime import datetime

import pytest
from rest_framework import serializers as s
from rest_framework.exceptions import APIException

from tests.census.corpus_census_D09 import (
    NESTED, ROOT_CORPUS, TEXT_CORPUS, UNKNOWN, invalid_contract, opaque_json,
)
from tests.census.input_inventory_census_D09 import codes, input_fields, instantiate
from tests.census.adapters.d09_text import text_contract, utf8_boundaries
from tests.census.adapters.d09_contracts import ERRORS, assert_error, inherits, rejection_contract
from tests.census.adapters.d09_fields import (
    PLAIN_TEXT, REJECTED_TEXT, SAFE_INTEGERS, WALL_CLOCK, custom_text, machine_document,
    max_items_boundaries, max_items_limit, max_items_oracle, numeric_text_code, owner,
)

TEXT_FIELDS = {s.CharField, s.EmailField, s.URLField, s.SlugField, s.RegexField}
SCALAR_REJECTIONS = (s.BooleanField, s.IntegerField, s.FloatField, s.DecimalField,
                     s.DateTimeField, s.DateField, s.TimeField, s.DurationField,
                     s.UUIDField, s.FileField, s.ListSerializer, s.ListField,
                     s.DictField, s.ManyRelatedField, s.MultipleChoiceField)


def assert_rejection(call, status, code, count=1):
    with pytest.raises(APIException) as failure:
        call()
    assert failure.value.status_code == status
    actual = codes(failure.value.get_codes())
    assert actual == (code if isinstance(code, tuple) else (code,) * count)
    return failure.value


def assert_root(serializer, value):
    with pytest.raises(ERRORS) as failure:
        serializer.to_internal_value(value)
    status, expected, wire_code = rejection_contract(serializer)
    if isinstance(value, str) and inherits(serializer, "apps.devices.serializers_input.StorableSerializer"):
        # The storage check of the device serializers reports its refusal of the text beside the wrong type.
        expected += (("max_length",) if len(value) > 1_000_000 else ()) + (
            ("null_characters_not_allowed",) if "\x00" in value else ())
    assert_error(failure.value, (status, expected, wire_code))


def roots(operation, schemas):
    for schema in schemas:
        serializer = instantiate(schema)
        if isinstance(serializer, s.ListSerializer):
            assert_rejection(lambda: serializer.to_internal_value({"unexpected": True}),
                             400, "not_a_list")
            continue
        for label, value in ROOT_CORPUS:
            assert_root(serializer, value)


def types(operation, schemas):
    for schema in schemas:
        for path, field in input_fields(instantiate(schema)):
            payloads, code = invalid_contract(field)
            if isinstance(field, s.MultipleChoiceField):
                assert_rejection(lambda: field.run_validation([UNKNOWN]), 400, "invalid_choice")
                assert_rejection(lambda: field.run_validation({UNKNOWN: True}), 400, "invalid_choice")
            for value in payloads:
                if isinstance(field, s.Serializer):
                    assert_root(field, value)
                else:
                    assert_rejection(lambda: field.run_validation(value), 400, code)
            if field.allow_null:
                assert field.run_validation(None) is None, (operation.key, path)
            else:
                assert_rejection(lambda: field.run_validation(None), 400, "null")


def text(operation, schemas):
    for schema in schemas:
        for path, field in input_fields(instantiate(schema)):
            # Exact base types only: domain subclasses need additional semantic
            # oracles, rather than being assumed equivalent to their base class.
            semantic = custom_text(field)
            if semantic is not None:
                for label, value in TEXT_CORPUS:
                    assert_rejection(lambda: field.run_validation(value), 400, semantic)
                if owner(field) == WALL_CLOCK:
                    # 1290 sweep: accept a naive datetime and reject an offset; backend/apps/notifications/serializers_notices.py:22
                    assert field.run_validation("2026-12-03T09:30") == datetime(2026, 12, 3, 9, 30)
                    assert_rejection(lambda: field.run_validation("2026-12-03T09:30+05:30"), 400, "invalid")
            elif type(field) in TEXT_FIELDS or owner(field) in PLAIN_TEXT:
                for label, value in (*TEXT_CORPUS, *utf8_boundaries(field)):
                    expected, errors = text_contract(field, label, value)
                    if errors:
                        assert_rejection(lambda: field.run_validation(value), 400, tuple(errors))
                    else:
                        assert field.run_validation(value) == expected, (operation.key, path, label)
                if any(getattr(validator, "__module__", "") == "apps.notifications.serializers_notices"
                       and getattr(validator, "__name__", "") == "_web_link" for validator in field.validators):
                    # 1290 sweep: only web links, with blank accepted; backend/apps/notifications/serializers_notices.py:11,40
                    assert field.run_validation("https://example.org/") == "https://example.org/"
                    assert field.run_validation("") == ""
                    assert_rejection(lambda: field.run_validation("ftp://example.org/"), 400, "invalid")
            elif (document := machine_document(field)) is not None:
                limit, accepted, refused = document
                # 1290 sweep: check both codes when the length and shape validators reject;
                # backend/apps/machines/views_materials.py:58, backend/apps/machines/serializers_machines.py:169,
                # backend/apps/core/input_bounds.py:15
                for value in [*(value for _, value in TEXT_CORPUS), NESTED, *refused]:
                    codes_expected = ("max_length", "invalid") if limit is not None and len(value) > limit else "invalid"
                    assert_rejection(lambda: field.run_validation(value), 400, codes_expected)
                for value in accepted:
                    assert field.run_validation(value) == value, (operation.key, path)
                if limit is not None:
                    oversized = [accepted[-1][0]] * (limit + 1)
                    assert_rejection(lambda: field.run_validation(oversized), 400, ("max_length", "invalid"))
            elif max_items_limit(field) is not None:
                for label, value in TEXT_CORPUS:
                    if max_items_oracle(field, value):
                        assert_rejection(lambda: field.run_validation(value), 400, "max_length")
                    else:
                        assert field.run_validation(value) == value, (operation.key, path, label)
                # Boundary: exactly N keys/items/characters pass, N+1 are refused as max_length.
                accepted, refused = max_items_boundaries(field)
                for value in accepted:
                    assert field.run_validation(value) == value, (operation.key, path, "at-limit")
                for value in refused:
                    assert_rejection(lambda: field.run_validation(value), 400, "max_length")
            elif opaque_json(field):
                assert not getattr(field, "binary", False) and not field.validators, (
                    operation.key, path, "Missing binary/validated JSON oracle")
                for value in [*(value for _, value in TEXT_CORPUS), NESTED, {UNKNOWN: NESTED}]:
                    decoded = field.run_validation(value)
                    assert decoded == value, (operation.key, path)
                    assert json.loads(json.dumps(decoded)) == value
            elif isinstance(field, s.ChoiceField) and not isinstance(field, s.MultipleChoiceField):
                for label, value in TEXT_CORPUS:
                    if value in field.choices:
                        assert field.run_validation(value) == field.choice_strings_to_values[str(value)]
                    else:
                        assert_rejection(lambda: field.run_validation(value), 400, "invalid_choice")
            elif isinstance(field, SCALAR_REJECTIONS):
                _payloads, code = invalid_contract(field)
                for label, value in TEXT_CORPUS:
                    expected = numeric_text_code(field, value, code)
                    assert_rejection(lambda: field.run_validation(value), 400, expected)
            elif isinstance(field, s.Serializer):
                for label, value in TEXT_CORPUS:
                    assert_root(field, value)
            elif isinstance(field, s.PrimaryKeyRelatedField):
                for label, value in TEXT_CORPUS:
                    assert_rejection(lambda: field.run_validation(value), 400, "incorrect_type")
            else:
                raise AssertionError((operation.key, path, "Missing exercised text oracle", owner(field)))


def unknown(operation, schemas):
    for schema in schemas:
        root = instantiate(schema)
        nested = [field for _path, field in input_fields(root) if isinstance(field, s.Serializer)]
        for source in [root, *nested]:
            if isinstance(source, s.ListSerializer):
                source = source.child
            serializer = instantiate(source, partial=True)
            serializer.parent = None
            payload = {UNKNOWN: {"markup": TEXT_CORPUS[1][1], "nested": NESTED}}
            expected = {}
            # kit_serializers normalizes an explicit UUID after DRF decoding.
            # An invented partial child without its key is not a valid peer
            # fixture. Supply the identity and assert its exact preservation.
            if owner(serializer) in {"apps.inventory.kit_serializers.KitComponentSerializer",
                                     "apps.inventory.kit_serializers.KitCountSerializer"}:
                expected = {"key": "00000000-0000-0000-0000-000000000009"}
                payload.update(expected)
            try:
                decoded = serializer.to_internal_value(payload)
            except ERRORS as error:
                assert_error(error, rejection_contract(serializer, unknown=True))
                if inherits(serializer, "apps.machines.views_materials.MaterialSerializer"):
                    # 1290 sweep: the caller's key is reported exactly; backend/apps/machines/views_materials.py:70
                    assert error.get_codes() == {UNKNOWN: "invalid", "code": "invalid"}
                    reserved = assert_rejection(lambda: serializer.to_internal_value({"code": "invented", "id": 1}),
                                                400, ("invalid", "invalid", "invalid"))
                    assert reserved.detail["code"] == "unexpected_field"
                    assert reserved.get_codes() == {"non_field_errors": "invalid", "id": "invalid", "code": "invalid"}
                if type(error).__name__ == "ProgrammeError" and error.detail["code"] == "unknown_fields":
                    assert error.detail["fields"] == {UNKNOWN: ["Unknown field."]}
            else:
                # DRF's documented unknown-key behavior (also documented by the
                # loan submit serializer) is acceptance with removal, not storage.
                assert decoded == expected, (operation.key, type(serializer))


def supported(operation, schemas):
    missing = []
    for schema in schemas:
        for path, field in input_fields(instantiate(schema)):
            if not (type(field) in TEXT_FIELDS or opaque_json(field)
                    or owner(field) in PLAIN_TEXT | REJECTED_TEXT | SAFE_INTEGERS
                    or custom_text(field) is not None or max_items_limit(field) is not None
                    or isinstance(field, s.PrimaryKeyRelatedField)
                    or isinstance(field, (s.ChoiceField, s.Serializer, *SCALAR_REJECTIONS))):
                missing.append((path, type(field).__module__, type(field).__qualname__))
    # Never silently credit Regex/custom/relational fields from a base-field check.
    assert missing == [], {"missing_domain_text_oracles": missing, "operation": operation.key}


def prepared_corpus(operation, prepared):
    assert prepared.serializer is not None, (operation.key, "No concrete decoder to exercise")
    for check in (roots, types, text, unknown, supported):
        check(operation, (prepared.serializer,))

