"""D01: a member's own answers, with protected data encrypted (rows: http_rows_staff)."""
import pytest

from tests.census.http_proof_census_D01 import case, prove
from tests.census.http_rows_staff_census_D01 import ANSWERS as ROWS
from tests.events.conftest import event_test_host  # noqa: F401
from tests.events.test_registration_answer_edit_v2 import encryption_on, world  # noqa: F401


@pytest.mark.parametrize("row", [case(row) for row in ROWS])
def test_the_route_refuses_every_wrong_body_unchanged(row, request, monkeypatch):
    prove(row, request, monkeypatch)
