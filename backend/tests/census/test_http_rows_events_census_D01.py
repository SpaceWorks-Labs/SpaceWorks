"""D01: the event writes refuse every wrong body unchanged and accept the border (rows: http_rows_staff)."""
import pytest

from tests.census.http_proof_census_D01 import case, prove
from tests.census.http_rows_staff_census_D01 import EVENTS as ROWS
from tests.events.conftest import event_test_host  # noqa: F401
from tests.events.test_unit_scope_wider_1_badges import desk as badge_desk  # noqa: F401
from tests.fork_parity.test_lim_g_event_sponsors import world as sponsor_world  # noqa: F401


@pytest.mark.parametrize("row", [case(row) for row in ROWS])
def test_the_route_refuses_every_wrong_body_unchanged(row, request, monkeypatch):
    prove(row, request, monkeypatch)
