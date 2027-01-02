"""Exact family joins: live discovery owns the universe, never the case registry."""
import ast
from pathlib import Path

import pytest

from tests.census.discovery_census_D10 import declared_state_fields, state_writers
from tests.census.generated_makerspaces_census_D10 import (
    FAMILIES, field_cases, parameters, remaining, writer_cases,
)

pytestmark = pytest.mark.area_membership


def test_every_makerspaces_family_has_live_choices_and_a_real_asserting_runner():
    fields = {item.key for item in declared_state_fields()}
    writers = {item.key for item in state_writers()}
    assert set(field_cases()) <= fields
    assert set(writer_cases()) <= writers
    assert len(field_cases()) == len(FAMILIES) == 3
    assert len(writer_cases()) == 9
    for family in FAMILIES:
        assert family.model.__module__ + "." + family.model.__name__ == family.model_path
        assert set(parameters(family)) == {
            (state, action) for state, _ in family.model._meta.get_field("status").flatchoices
            for action in family.commands}
    for proof in set(field_cases().values()) | set(writer_cases().values()):
        filename, symbol = proof.split("::")
        module = ast.parse((Path(__file__).parent / filename).read_text(encoding="utf-8-sig"))
        matches = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == symbol]
        assert len(matches) == 1, proof
        assert any(isinstance(node, ast.Assert) for node in ast.walk(matches[0])), proof


def test_unconstructed_makerspaces_fields_and_writers_keep_every_exact_key_and_fact():
    gaps = remaining()
    assert set(gaps["fields"]) == {item.key for item in declared_state_fields()
        if item.key.startswith("apps.makerspaces.")} - set(field_cases())
    assert set(gaps["writers"]) == {item.key for item in state_writers()
        if item.key.startswith("apps.makerspaces.")} - set(writer_cases())
    assert all(value.strip() and "\n" not in value for found in gaps.values() for value in found.values())
    assert "apps.makerspaces.models_memberships.MakerspaceMembership.status" in gaps["fields"]
    assert "apps.makerspaces.membership_erasure.approve" in gaps["writers"]
    assert "approve/reject send notify_erasure_decision" in gaps["writers"]["apps.makerspaces.membership_erasure.approve"]
    assert remaining(field_cases(), writer_cases()) == gaps
