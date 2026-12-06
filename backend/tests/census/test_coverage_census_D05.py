"""Fail on new helper callers, new independent arithmetic, or stale proof/exemption joins."""
import ast
from pathlib import Path

import pytest

from tests.census.coverage_census_D05 import ARITHMETIC_EXEMPTIONS, PROOFS
from tests.census.source_census_D05 import calculators, money_arithmetic

pytestmark = pytest.mark.area_payments_ledger
HERE = Path(__file__).resolve().parent
OPERATIONS = {**calculators(), **money_arithmetic()}


def test_every_discovered_operation_has_a_case_or_an_exact_reason():
    assert set(PROOFS).isdisjoint(ARITHMETIC_EXEMPTIONS)
    assert set(OPERATIONS) == set(PROOFS) | set(ARITHMETIC_EXEMPTIONS)
    # Calling a money helper is never itself an exemption from a money behavior case.
    assert set(calculators()) <= set(PROOFS)
    assert all(reason.strip() and "\n" not in reason for reason in ARITHMETIC_EXEMPTIONS.values())


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_proof_joins_point_to_real_asserting_census_tests(operation):
    if operation in ARITHMETIC_EXEMPTIONS:
        assert ARITHMETIC_EXEMPTIONS[operation].strip()
        return
    filename, test_name = PROOFS[operation].split("::")
    assert filename.endswith("_census_D05.py")
    tree = ast.parse((HERE / filename).read_text(encoding="utf-8-sig"))
    matching = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == test_name]
    assert len(matching) == 1
    assert [node for node in ast.walk(matching[0]) if isinstance(node, ast.Assert)]
