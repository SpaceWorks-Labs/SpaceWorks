"""Tenantless staff routes: a foreign or missing tenant HINT is refused like any other foreign tenant.

A staff route with no makerspace in its path, body or registered query key takes its tenant from the session; the
shared origin-scope resolver (`origin_scope_routes.request_route_targets`) nevertheless reads `?makerspace_id=` on every
non-global route and refuses a hint outside the caller's scope. The probe builds a valid LOCAL command, proves the
unhinted HOME request is admitted, then sends the same request with the hint set to the foreign and to a missing
tenant: both must give the decided foreign answer, identical, with no domain write.
"""
import pytest

from apps.makerspaces.origin_scope_routes import BODY_SCOPED_ROUTES, QUERY_MAKERSPACE_PARAMS, QUERY_SCOPED_ROUTES
from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, select
from tests.census.inv_probe_D07 import admitted, early, platform_only, refusal_pair, worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send, staff
from tests.census.test_generated_objects_census_D07 import generated_cases
from tests.census.test_objects_census_D07 import OBJECT_HTTP_CASES, object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_tenantless]


def eligible():
    """Staff operations with no tenant location, no registry object case and no generated slot case."""
    generated = {op.key for op, *_rest in generated_cases()}
    result = []
    for op in operations():
        if not staff(op):
            continue
        located = ("<int:makerspace_id>" in op.path or "<int:makerspace_pk>" in op.path
                   or (op.bare_name in BODY_SCOPED_ROUTES and op.method in {"POST", "PUT", "PATCH", "DELETE"})
                   or op.bare_name in QUERY_SCOPED_ROUTES or op.bare_name in QUERY_MAKERSPACE_PARAMS)
        if not located and op.key not in OBJECT_HTTP_CASES and op.key not in generated:
            result.append(op)
    return result


@pytest.mark.parametrize("op", [pytest.param(op, id=case_id(op), marks=getattr(pytest.mark, "inv_" + app_of(op)))
                                for op in select("tenantless", eligible(), case_id)])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_tenantless_staff_route_conceals_a_foreign_and_missing_tenant_hint(op, transport, object_world):
    from tests.census.assertions_census_D07 import identical_native_refusals
    from tests.census.oracles_census_D07 import foreign_answer

    home, away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)
    before = domain_audit_count()
    responses = []
    for tenant in (away.space.pk, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, bindings=prepared.bindings,
                                  query={**(prepared.query or {}), "makerspace_id": tenant}))
        assert domain_audit_count() == before
    for response in responses:
        assert answer(response) == foreign_answer(op, transport), (op.key, transport, response.data)
    with identical_native_refusals(responses, transport):
        assert refusal_pair(responses), [row.data for row in responses]
