"""Admission-gate adapter for non-staff DRF operations (D07 inventory, obligation 5, TIER B).

A weaker adapter than a tenant/object probe, and reported as such: it proves only that an ANONYMOUS caller meets the
route's declared admission gate. A route declaring an authentication class (IsAuthenticated, IsActiveStaff, device
or session permissions ...) must refuse the anonymous caller with 401/403/404 and a typed code; an open route
(AllowAny / signed-token) must not fail with a server error. No domain write may happen either way. It does not
claim anything about foreign tenants or objects: those are the slot probes' job.
"""
import pytest
from rest_framework.test import APIClient

from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inv_open_sets_D07 import permission_names, route_kind
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, select
from tests.census.inventory_census_D07 import answer, operations, send, staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.inv_gate]

AUTHENTICATED = frozenset({
    "IsAuthenticated", "IsActiveStaff", "IsActiveSuperAdmin", "DeviceRoutePermission", "IsDeviceAccessToken",
    "IsBrowserSession", "IsActiveRequester", "MemberPersonOnly", "IsSuperadminOrRecoveryPrincipal",
})


def eligible():
    """Every non-staff DRF mount, including the ones outside /api/ (share pages, robots, sitemap, docs, well-known)."""
    return [op for op in operations(api_only=False) if route_kind(op) == "drf" and not staff(op)]


@pytest.mark.parametrize("op", [pytest.param(op, id=case_id(op), marks=getattr(pytest.mark, "inv_" + app_of(op)))
                                for op in select("gate", eligible(), case_id)])
def test_anonymous_caller_meets_the_declared_admission_gate(op):
    declared = set(permission_names(op))
    with no_domain_writes(route_name=op.bare_name):
        response = send(APIClient(REMOTE_ADDR="203.0.113.25"), op)
    status, code = answer(response)
    assert status < 500, (op.key, status)
    if declared & AUTHENTICATED and not declared & {"AllowAny"}:
        assert status in {401, 403, 404}, (op.key, sorted(declared), status, code)
        assert code is not None or status == 404, (op.key, status, getattr(response, "data", None))
