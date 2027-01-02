"""Use the D07 module-scoped tenant and actor roster across rollback-isolated cases."""

import pytest

from tests.census.conftest import (  # noqa: F401 - reuse the census fixture isolation and I/O guards
    census_http_gate_lock_guard,
    census_no_real_dns,
    census_no_timed_usage_flush,
    census_object_world_case_isolation,
    census_station_pin_pepper,
)
from tests.census.test_objects_census_D07 import object_world  # noqa: F401 - fixture dependency
from tests.census.test_role_matrix_census_D07 import (
    matrix_external_doubles as matrix_external_doubles,
    role_matrix_world as role_matrix_world,
)
from tests.write_admission_census.builders import generated_request
from tests.write_admission_census.catalog import generated_cases
from tests.write_admission_census.race import STATES, assert_admission


pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.area_tenant_migration]


@pytest.mark.parametrize("state,code", STATES)
@pytest.mark.parametrize("case", [
    pytest.param(case, id=f"{case.family}-{key[0]}-{key[1]}")
    for key, case in sorted(generated_cases().items())
    if not case.committed and case.source in {"D07 role matrix", "D07 object fixture", "OpenAPI example"}
])
def test_generated_write_admission_race(case, state, code, role_matrix_world, settings, monkeypatch):
    with generated_request(case, role_matrix_world, settings, monkeypatch) as request:
        assert_admission(request, state, code, monkeypatch)
