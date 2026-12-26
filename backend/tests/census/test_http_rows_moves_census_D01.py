"""D01: ending or undoing a space move (rows: http_rows_staff)."""
import pytest

from tests.census.http_proof_census_D01 import case, prove
from tests.census.http_rows_staff_census_D01 import MOVES as ROWS
from tests.tenant_migration.test_source_pause import client_for, encryption_key  # noqa: F401


@pytest.mark.parametrize("row", [case(row) for row in ROWS])
def test_the_route_refuses_every_wrong_body_unchanged(row, request, monkeypatch):
    prove(row, request, monkeypatch)
