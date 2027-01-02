"""D07 inventory lane A: the tenant hint of a route a space manager is never admitted to is refused identically (obligation 6).

These staff routes carry no tenant in path, body or registered query key and need PLATFORM authority (`IsActiveSuperAdmin`, or the
inline superadmin check) or are retired writers that always refuse (`users/<role>` POST), so the shared tenantless probe's admitted
HOME control cannot exist for the census Space Manager. The shared origin-scope resolver reads `?makerspace_id=` before any
permission is consulted: a real foreign tenant and a missing one must both give the decided foreign answer, identical (status,
code, body), with no domain write. The unhinted request is answered without a crash (the role matrix census proves it is refused).
"""
import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_a_03_D07 import HINT, hint_operations, pinned
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inv_probe_D07 import refusal_pair, worlds
from tests.census.inventory_census_D07 import MISSING, answer, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a_hint]


def cases():
    keep = None if qualifying(lane="a") else pinned(HINT)
    return [pytest.param(op, id=case_id(op), marks=getattr(pytest.mark, "inv_" + app_of(op)))
            for op in hint_operations() if keep is None or case_id(op) in keep]


@pytest.mark.parametrize("op", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_tenant_hint_is_refused_identically_for_a_foreign_and_a_missing_tenant(op, transport, object_world):
    from tests.census.assertions_census_D07 import identical_native_refusals
    from tests.census.oracles_census_D07 import foreign_answer
    home, away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    plain = send(client, op, body=prepared.body, query=prepared.query, bindings=prepared.bindings)
    assert plain.status_code < 500, (op.key, transport, plain.status_code)  # the unhinted request is answered, never a crash
    before, responses = domain_audit_count(), []
    for tenant in (away.space.pk, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, bindings=prepared.bindings,
                                  query={**(prepared.query or {}), "makerspace_id": tenant}))
        assert domain_audit_count() == before
    for response in responses:
        assert answer(response) == foreign_answer(op, transport), (op.key, transport, response.data)
    with identical_native_refusals(responses, transport):
        assert refusal_pair(responses), [(answer(r), r.data) for r in responses]
