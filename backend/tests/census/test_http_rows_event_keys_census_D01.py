"""D01: event writes that need the station and credential keys (rows: http_rows_staff)."""
import pytest

from tests.census.http_proof_census_D01 import case, prove
from tests.census.http_rows_staff_census_D01 import EVENT_KEYS as ROWS
from tests.events.conftest import event_test_host  # noqa: F401
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401
from tests.events.test_event_checkin_station import station_settings  # noqa: F401
from tests.events.test_paid_place_money_back import empty_place  # noqa: F401


@pytest.mark.parametrize("row", [case(row) for row in ROWS])
def test_the_route_refuses_every_wrong_body_unchanged(row, request, monkeypatch):
    prove(row, request, monkeypatch)
