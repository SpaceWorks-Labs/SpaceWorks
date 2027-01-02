"""D01: staff and platform writes refuse every wrong body unchanged and accept the border (rows: http_rows_staff)."""
import pytest

from tests.census.http_proof_census_D01 import case, prove
from tests.census.http_rows_staff_census_D01 import STAFF as ROWS
from tests.managed_hosting.test_checkout_idempotent_845 import world as hosting_world  # noqa: F401


@pytest.mark.parametrize("row", [case(row) for row in ROWS])
def test_the_route_refuses_every_wrong_body_unchanged(row, request, monkeypatch):
    prove(row, request, monkeypatch)
