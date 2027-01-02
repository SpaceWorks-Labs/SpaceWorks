"""Commands that prepare credentials or durable storage need real autocommit."""

import pytest

from tests.census.conftest import (  # noqa: F401 - reuse the census I/O and advisory-lock guards
    census_http_gate_lock_guard,
    census_no_real_dns,
    census_no_timed_usage_flush,
    census_station_pin_pepper,
)
from tests.census.test_inv_lane_b_02_D07 import committed_world  # noqa: F401 - fixture dependency
from tests.census.test_role_matrix_census_D07 import matrix_external_doubles  # noqa: F401 - provider doubles
from tests.write_admission_census.builders import committed_request
from tests.write_admission_census.catalog import generated_cases
from tests.write_admission_census.race import STATES, assert_admission


pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenancy, pytest.mark.area_tenant_migration]


@pytest.mark.parametrize("state,code", STATES)
@pytest.mark.parametrize("case", [
    pytest.param(case, id=f"{case.family}-{key[0]}-{key[1]}")
    for key, case in sorted(generated_cases().items()) if case.committed
])
def test_committed_write_admission_race(case, state, code, settings, monkeypatch, request):
    with committed_request(case, settings, request, monkeypatch) as command:
        assert_admission(command, state, code, monkeypatch)
