"""Regression contracts for the exact, fail-closed source-family boundary."""
import ast
from dataclasses import replace

import pytest

from tests.census.generated_source_census_D10 import (
    SourceGap, definitions, exception_class, negative_reason, qualified, table_shape, writer_reasons,
)
from tests.census.discovery_census_D10 import state_writers

pytestmark = pytest.mark.area_api_contract

GUARD = """
def change(row, destination):
    if (row.status, destination) not in EDGES:
        raise Conflict()
    row.status = destination
"""


def test_complete_table_shape_binds_the_same_receiver_field_and_destination():
    node = ast.parse(GUARD).body[0]
    field, table, error = table_shape(node)
    assert (field, ast.unparse(table), ast.unparse(error)) == ("status", "EDGES", "Conflict")


@pytest.mark.parametrize("text", [
    GUARD + "    row.save()\n",
    GUARD.replace("row.status = destination", "other.status = destination"),
    GUARD.replace("row.status = destination", "row.status = 'observed'"),
    GUARD.replace("raise Conflict()", "raise Conflict() from side_effect()"),
    GUARD.replace("raise Conflict()", "raise Conflict(side_effect())"),
    GUARD.replace("not in EDGES", "in EDGES"),
    GUARD.replace("def change", "async def change"),
    GUARD.replace("def change", "@transaction.atomic\ndef change"),
    GUARD.replace("destination):", "destination='ready'):"),
    GUARD.replace("destination):", "destination, **kwargs):"),
    GUARD.replace("raise Conflict()", "raise Conflict()\n    else:\n        observe(row)"),
])
def test_unproven_assignment_persistence_or_control_flow_is_a_gap(text):
    with pytest.raises(SourceGap):
        table_shape(ast.parse(text).body[0])


def test_scalar_exception_family_requires_only_established_exception_bases():
    ordinary = ast.parse("class Refusal(APIException):\n    pass").body[0]
    assert exception_class(ordinary, {"APIException": "rest_framework.exceptions.APIException"}) is True
    for text in ("class Row(models.Model):\n    pass", "class Refusal(APIException, Unknown):\n    pass",
                 "class Refusal(Exception, metaclass=Unknown):\n    pass",
                 "class Refusal(Exception):\n    def __setattr__(self, key, value):\n        persist(value)"):
        assert exception_class(ast.parse(text).body[0], {"APIException": "rest_framework.exceptions.APIException"}) is False
    assert exception_class(ordinary, {"APIException": "<unresolved>"}) is False
    assert qualified(ast.parse("ICalEvent", mode="eval").body, {"ICalEvent": "icalendar.Event"}) == "icalendar.Event"


def test_every_writer_site_survives_the_exact_source_partition():
    found = definitions()
    reasons, gaps = writer_reasons()
    assert set(found) == {writer.key for writer in state_writers()}
    assert set(reasons).isdisjoint(gaps)
    assert set(reasons) | set(gaps) == set(found)
    assert all(value.strip() and "\n" not in value for value in reasons.values())
    assert all(value.strip() for value in gaps.values())


def test_an_additional_persistent_site_revokes_a_negative_writer_certificate():
    definition = definitions()["apps.events.calendar_feed_combined._booking_component"]
    assert "icalendar.Event" in negative_reason(definition)
    changed = replace(definition, sites=(*definition.sites, ast.parse("row.status = 'ready'").body[0].targets[0]))
    with pytest.raises(SourceGap, match="persistent receiver"):
        negative_reason(changed)


def test_per_guard_accounting_keeps_every_missing_key_and_fact():
    import json
    from tests.census.generated_gaps_census_D10 import report
    properties = {}
    keys = {"apps.events.hackathons.workflow.open": "events", "apps.integrations.worker.finish": "integrations"}
    counts = report(keys, {"apps.integrations.worker.finish"}, {}, label="state_writers",
                    record_property=properties.__setitem__, baseline=({}, {}),
                    gaps={"apps.events.hackathons.workflow.open": "sealed cohort constructor required"})
    assert counts == {
        "events.hackathons": {"total": 1, "before_missing": 1, "cases": 0, "reasons": 0, "remaining": 1},
        "integrations.worker": {"total": 1, "before_missing": 1, "cases": 1, "reasons": 0, "remaining": 0}}
    assert json.loads(properties["D10_round2_state_writers_named_gaps"]) == [{
        "key": "apps.events.hackathons.workflow.open", "family": "events.hackathons",
        "missing_fact": "sealed cohort constructor required"}]
    assert properties["D10_round3_state_writers_named_gaps"] == properties["D10_round2_state_writers_named_gaps"]
    assert json.loads(properties["D10_round3_state_writers_totals"]) == {
        "total": 2, "before_missing": 2, "remaining": 1, "cases": 1, "reasons": 0}
