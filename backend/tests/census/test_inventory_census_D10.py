"""Universal D10 closure guards: no unknown field, writer or GET can silently pass."""
import ast
from collections import Counter
from pathlib import Path

import pytest

from tests.census.coverage_census_D10 import (
    CARD_JOB_FINISH, FIELD_CASES, FIELD_EXEMPTIONS, READ_EXEMPTIONS, WRITER_CASES, WRITER_EXEMPTIONS,
    WRITE_ROUTE_CASES, WRITE_ROUTE_EXEMPTIONS,
)
from tests.census.discovery_census_D10 import (
    declared_state_fields, http_routes, live_state_fields, read_routes, state_writers,
)
from tests.census.adapters.d10_completion_routes import read_reasons
from tests.census.completion_census_D10 import assert_complete, route_cases
from tests.census.lists_census_D10 import ADAPTERS
from tests.census.generated_gaps_census_D10 import report
from tests.census.generated_routes_census_D10 import read_inventory, write_inventory
from tests.census.generated_source_census_D10 import writer_reasons
from tests.census.generated_tables_census_D10 import field_cases, writer_cases
from tests.census.generated_events_census_D10 import (
    field_cases as event_field_cases, writer_cases as event_writer_cases, remaining as event_gaps,
)
from tests.census.generated_makerspaces_census_D10 import (
    field_cases as space_field_cases, writer_cases as space_writer_cases, remaining as space_gaps,
)

pytestmark = [pytest.mark.area_api_contract]


def test_every_choice_field_has_a_case_or_written_exemption(record_property):
    found = {field.key for field in declared_state_fields()} | set(live_state_fields())
    universe = {key: key.split(".")[1] for key in found}
    baseline = {**field_cases(), **FIELD_CASES}
    generated = {**field_cases(), **event_field_cases(), **space_field_cases()}
    assert not set(generated) & set(FIELD_EXEMPTIONS)
    cases = {**generated, **FIELD_CASES}
    gaps = {field.key: f"{field.path}:{field.line}: choices={field.choices}; owning-service initial-state "
            "constructor and complete allowed/refused/effect/audit/replay policy required"
            for field in declared_state_fields() if field.key not in cases and field.key not in FIELD_EXEMPTIONS}
    gaps.update(event_gaps(cases.keys() | FIELD_EXEMPTIONS.keys())["fields"])
    gaps.update(space_gaps(cases.keys() | FIELD_EXEMPTIONS.keys())["fields"])
    report(universe, cases, FIELD_EXEMPTIONS, label="state_fields", record_property=record_property,
           baseline=(baseline, FIELD_EXEMPTIONS), gaps=gaps)
    assert_complete(universe, cases, FIELD_EXEMPTIONS, label="state_fields")


def test_every_state_writer_has_a_case_or_written_exemption(record_property):
    found = {writer.key: writer.path.split("/")[1] for writer in state_writers()}
    baseline = {**writer_cases(), **WRITER_CASES}
    generated = {**writer_cases(), **event_writer_cases(), **space_writer_cases()}
    assert not set(generated) & set(WRITER_EXEMPTIONS)
    cases = {**generated, **WRITER_CASES}
    added, gaps = writer_reasons(set(cases) | set(WRITER_EXEMPTIONS))
    reasons = {**WRITER_EXEMPTIONS, **added}
    gaps.update(event_gaps(excluded_writers=cases.keys() | reasons.keys())["writers"])
    gaps.update(space_gaps(excluded_writers=cases.keys() | reasons.keys())["writers"])
    report(found, cases, reasons, label="state_writers", gaps=gaps, record_property=record_property,
           baseline=(baseline, reasons))
    assert_complete(found, cases, reasons, label="state_writers")


def test_every_live_read_is_a_tested_list_or_has_a_written_non_list_reason(record_property):
    routes = read_routes()
    counts = Counter(route.name for route in routes)
    # A second mount with the same name must get its own adapter, because reverse()
    # would otherwise exercise just one of the mounted operations.
    assert {name: counts[name] for name in ADAPTERS} == {name: 1 for name in ADAPTERS}
    assert len({route.key for route in routes}) == len(routes)
    assert set(READ_EXEMPTIONS) <= set(counts), "Remove stale read exemptions"
    cases = {route.key for route in routes if route.name in ADAPTERS}
    cases |= set(route_cases("GET"))
    exemptions = {route.key: READ_EXEMPTIONS[route.name] for route in routes if route.name in READ_EXEMPTIONS}
    # Scalar reasons qualify only through unchanged DRF retrieve/serialization;
    # custom handlers and every untested list remain named coverage failures.
    exemptions.update({key: reason for key, reason in read_reasons().items() if key not in cases})
    baseline = (cases, dict(exemptions))
    generated, gaps = read_inventory()
    exemptions.update({key: reason for key, reason in generated.items() if key not in cases and key not in exemptions})
    universe = {route.key: route.view_cls.__module__ for route in routes}
    report(universe, cases, exemptions, label="reads", gaps=gaps, record_property=record_property, baseline=baseline)
    assert_complete(universe, cases, exemptions, label="reads")


def test_every_live_write_route_has_a_state_case_or_written_non_state_reason(record_property):
    routes = [route for route in http_routes() if route.method != "GET"]
    mounted = {(route.name, route.method) for route in routes}
    assert set(WRITE_ROUTE_CASES) | set(WRITE_ROUTE_EXEMPTIONS) <= mounted
    counts = Counter((route.name, route.method) for route in routes)
    assert all(counts[key] == 1 for key in WRITE_ROUTE_CASES)
    cases = {route.key for route in routes if (route.name, route.method) in WRITE_ROUTE_CASES}
    cases |= set(route_cases("WRITE"))
    exemptions = {route.key: WRITE_ROUTE_EXEMPTIONS[(route.name, route.method)] for route in routes
                  if (route.name, route.method) in WRITE_ROUTE_EXEMPTIONS}
    baseline = (cases, dict(exemptions))
    generated, gaps = write_inventory()
    exemptions.update({key: reason for key, reason in generated.items() if key not in cases and key not in exemptions})
    universe = {route.key: route.view_cls.__module__ for route in routes}
    report(universe, cases, exemptions, label="writes", gaps=gaps, record_property=record_property, baseline=baseline)
    assert_complete(universe, cases, exemptions, label="writes")


def test_every_exemption_dictionary_has_a_written_one_line_reason():
    for path in Path(__file__).parent.glob("*census_D10.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
                    and target.id.endswith("_EXEMPTIONS") for target in node.targets):
                reasons = ast.literal_eval(node.value)
                assert isinstance(reasons, dict), (path.name, node.lineno)
                assert all(isinstance(value, str) and value.strip() and "\n" not in value
                           for value in reasons.values()), (path.name, node.lineno)


@pytest.mark.parametrize("proof", sorted(set(FIELD_CASES.values()) | set(WRITER_CASES.values())
    | set(WRITE_ROUTE_CASES.values()) | set(route_cases("GET").values()) | set(route_cases("WRITE").values())
    | set(field_cases().values()) | set(writer_cases().values())
    | set(event_field_cases().values()) | set(event_writer_cases().values())
    | set(space_field_cases().values()) | set(space_writer_cases().values())))
def test_every_proof_reference_names_an_asserting_test(proof):
    filename, symbol = proof.split("::")
    path = Path(__file__).parent / filename
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == symbol]
    assert len(functions) == 1, proof
    # 1290 sweep: verify the cited D04 helper is registered as a database case; backend/apps/card_designs/job_runner.py:51
    if proof == CARD_JOB_FINISH:
        from tests.census.round11_ad2_04_census_D04 import CASES, DATABASE_CASES

        key = "apps/card_designs/job_runner.py::_finish"
        assert key in DATABASE_CASES and callable(CASES[key]), proof
    else:
        assert symbol.startswith("test_")
    assert any(isinstance(node, ast.Assert) for node in ast.walk(functions[0])), proof
