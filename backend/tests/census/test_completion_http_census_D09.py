"""Complete scalar-CRUD hostile corpus, from mounted model/input declarations."""
import json

import pytest
from rest_framework import serializers as s

from tests.census.adapters.d09_crud import contract, family_operations, run
from tests.census.adapters.d09_depth import decoder_accepts
from tests.census.adapters.d09_factory import seeded_world
from tests.census.adapters.d09_fields import numeric_text_code
from tests.census.adapters.d09_text import text_contract
from tests.census.defects_census_D09 import SlugLengthDefect
from tests.census.corpus_census_D09 import (
    DEEP_ARRAY_JSON, DEEP_JSON, MALFORMED_JSON, NESTED, ROOT_CORPUS,
    TEXT_CORPUS, UNKNOWN, invalid_contract,
)
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_api_contract]
WRITES = family_operations()
COMPLETE_HTTP_KEYS = frozenset(operation.key for operation in WRITES)


@pytest.fixture
def world():
    with seed_context(transactional=True):
        yield seeded_world()


def test_scalar_crud_family_has_an_exact_contract_for_every_discovered_write_and_field():
    from tests.census.test_http_census_D09 import COMPLETE_HTTP_KEYS as registered

    assert WRITES, "The family must not silently disappear"
    assert len(COMPLETE_HTTP_KEYS) == len(WRITES)
    assert registered == COMPLETE_HTTP_KEYS
    for operation in WRITES:
        schema, status, action = contract(operation)
        assert status == (201 if operation.method == "POST" else 200)
        assert action == ("category.created" if operation.method == "POST" else "category.updated")
        assert {name for name, field in schema().fields.items() if not field.read_only}


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_family_write_first_proves_its_valid_local_http_persistence_and_rendering(operation, transport, world):
    run(operation, world, transport)


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_family_write_refuses_all_hostile_roots_and_malformed_wire_without_writes(operation, transport, world):
    run(operation, world, transport)
    for label, value in ROOT_CORPUS:
        run(operation, world, transport, raw=json.dumps(value, ensure_ascii=False).encode("utf-8"),
            errors={"non_field_errors": ["null" if label == "null" else "invalid"]})
    for _label, wire in MALFORMED_JSON:
        run(operation, world, transport, raw=wire, wire_code="parse_error")


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_declared_scalar_field_has_exact_wrong_type_null_and_hostile_text_http_cases(operation, transport, world):
    run(operation, world, transport)
    schema, _status, _action = contract(operation)
    for name, field in schema().fields.items():
        if field.read_only:
            continue
        payloads, code = invalid_contract(field)
        for value in payloads:
            run(operation, world, transport, {name: value}, errors={name: [code]})
        run(operation, world, transport, {name: None},
            errors=None if field.allow_null else {name: ["null"]})
        run(operation, world, transport, drop=(name,),
            errors={name: ["required"]} if field.required and operation.method != "PATCH" else None)


def text_cases():
    for operation in WRITES:
        schema, _status, _action = contract(operation)
        for name, field in schema().fields.items():
            if field.read_only:
                continue
            for label, value in TEXT_CORPUS:
                marks = []
                yield pytest.param(operation, name, label, value, marks=marks,
                                   id=f"{operation.key}:{name}:{label}")


@pytest.mark.parametrize("operation,name,label,value", list(text_cases()))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_each_hostile_scalar_text_has_an_independent_http_oracle(operation, name, label, value, transport, world):
    schema, _status, _action = contract(operation)
    field = schema().fields[name]
    _payloads, code = invalid_contract(field)
    if name == "slug" and label == "megabyte":
        assert len(value) > schema.Meta.model._meta.get_field(name).max_length
        errors = ["max_length"]  # Category.slug is varchar(120), regardless of the missing DTO bound.
    elif isinstance(field, s.ChoiceField):
        errors = None if value in field.choices else ["invalid_choice"]
    elif isinstance(field, s.CharField):
        _decoded, errors = text_contract(field, label, value)
    else:
        errors = [numeric_text_code(field, value, code)]
    from django.db import DataError
    try:
        run(operation, world, transport, {name: value}, errors={name: list(errors)} if errors else None)
    except DataError as error:
        if name != "slug" or label != "megabyte" or getattr(error.__cause__, "pgcode", None) != "22001":
            raise
        raise SlugLengthDefect("Oversized slug must return 400/slug/max_length without writes") from error


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unknown_nested_json_and_read_only_fields_never_reach_storage_or_rendering(operation, transport, world):
    run(operation, world, transport)
    run(operation, world, transport, {UNKNOWN: {"document": NESTED, "text": dict(TEXT_CORPUS)}})
    schema, _status, _action = contract(operation)
    for name, field in schema().fields.items():
        if field.read_only:
            # Origin/selected-tenant admission inspects this hint before DRF
            # discards read-only fields (481/494 and native selection policy).
            # Decision 593(1): an invalid hint beside a path tenant the actor stands in is a refusal the
            # caller can already see in its own request: 403, not the concealing 404.
            path_tenant = "<int:makerspace_id>" in operation.path or "<int:makerspace_pk>" in operation.path
            refusal = ((404, "not_found") if transport == "browser" and not path_tenant
                       else (403, "permission_denied"))
            run(operation, world, transport, {name: {UNKNOWN: NESTED}},
                refusal=refusal if name == "makerspace" else None)


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_parent_off_refuses_exactly_and_back_on_restores_the_same_data(operation, transport, world):
    from tests.census.adapters.d09_crud import prepare, snapshot, wire

    run(operation, world, transport)
    modules = list(world.space.enabled_modules)
    try:
        prepared = prepare(operation, world, transport)
        world.space.enabled_modules = [key for key in modules if key != "public_inventory"]
        world.space.save(update_fields=["enabled_modules"])
        previous = snapshot()
        refused = wire(prepared, prepared.body)
        assert (refused.status_code, refused.data["code"]) == (404, "module_disabled")
        assert snapshot() == previous
        world.space.enabled_modules = modules
        world.space.save(update_fields=["enabled_modules"])
        assert snapshot() == previous
        run(operation, world, transport)
    finally:
        world.space.enabled_modules = modules
        world.space.save(update_fields=["enabled_modules"])
        world.space.refresh_from_db()


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("unrelated", ["lending", "payments"])
def test_category_input_and_retained_inventory_survive_connected_module_switches(operation, transport, unrelated, world):
    modules = list(world.space.enabled_modules)
    try:
        world.space.enabled_modules = [key for key in modules if key != unrelated]
        world.space.save(update_fields=["enabled_modules"])
        run(operation, world, transport)
        world.space.enabled_modules = modules
        world.space.save(update_fields=["enabled_modules"])
        run(operation, world, transport)
    finally:
        world.space.enabled_modules = modules
        world.space.save(update_fields=["enabled_modules"])
        world.space.refresh_from_db()


@pytest.mark.parametrize("operation", WRITES, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.xfail(strict=True, raises=RecursionError,
    condition=not decoder_accepts(DEEP_JSON) or not decoder_accepts(DEEP_ARRAY_JSON),
    reason="CENSUS-D09-1: unbounded JSONParser leaks interpreter exhaustion")
def test_deep_json_has_the_same_exact_http_contract_and_effects_as_its_wire_type(operation, transport, world):
    run(operation, world, transport)
    if decoder_accepts(DEEP_ARRAY_JSON):
        run(operation, world, transport, raw=DEEP_ARRAY_JSON, errors={"non_field_errors": ["invalid"]})
    else:
        run(operation, world, transport, raw=DEEP_ARRAY_JSON, wire_code="parse_error")
    if decoder_accepts(DEEP_JSON):
        def merge(prepared):
            # Add a deep unknown key to a full valid body; no harness json.loads.
            return json.dumps(prepared.body).encode("utf-8")[:-1] + b',' + DEEP_JSON[1:]
        run(operation, world, transport, raw=merge)
    else:
        run(operation, world, transport, raw=DEEP_JSON, wire_code="parse_error")
