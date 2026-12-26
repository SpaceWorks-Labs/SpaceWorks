"""Generated foreign-object probes for every path slot whose model the code itself names (D07 inventory, obligation 1).

Same shape as `test_generated_object_selector_has_real_foreign_and_missing_probes`: a valid LOCAL command is
built by the shared factory, the unmodified HOME request must be admitted, then exactly one slot is replaced by
a real object of the other tenant and by a missing id. Staff routes keep the decided oracle; any other route has
no decided status, so the proof is differential: both answers are the SAME typed 4xx refusal (a foreign object
must not read as existing), with no domain write and no change to any seeded row.
"""
from uuid import UUID

import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.defects_census_D07 import consumable_refusals, object_marks, operator_refusals
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, select
from tests.census.inv_probe_D07 import admitted, early, is_refusal, platform_only, refusal_pair, worlds
from tests.census.inv_slots_D07 import eligible
from tests.census.inventory_census_D07 import MISSING, answer, send, staff
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_slots]


def ident(item):
    return case_id(item[0], item[2])


def cases():
    return [pytest.param(*item, id=ident(item), marks=[*object_marks(item[0], item[2]),
                                                       getattr(pytest.mark, "inv_" + app_of(item[0]))])
            for item in select("slots", eligible(), ident)]


def slot_value(converter, selector, kind, prepared, world):
    """The value a prepared request binds for the slot (a tenant slot the route does not bind is the world's space)."""
    if kind == "tenant" and selector not in prepared.bindings:
        return world.space.slug if converter == "slug" else world.space.pk
    return prepared.bindings[selector]


def seeded(op, world, transport):
    """`prepare` with the state this route's HOME control needs (`d07_generated_state`)."""
    from tests.census.adapters.d07_generated_state import seed
    state = seed(op, world)
    prepared = prepare(op, world, transport=transport, bindings=state.bindings or None, values=state.values or None)
    if state.finish:
        state.finish(prepared)
    return prepared


def platform_host(client):
    """The same signed-in client, asking on the platform host (the shared client keeps its own host)."""
    from copy import copy
    other = copy(client)
    other.defaults = {**client.defaults, "HTTP_HOST": "localhost"}
    return other


@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_generated_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world, settings):
    from tests.census.adapters import d07_generated_state
    from tests.census.oracles_census_D07 import foreign_answer

    d07_generated_state.environment(op, settings)

    home, away = worlds(object_world)
    client = object_world.clients[transport]
    # Final integration (decision 1084(4a)): `prepare` runs the state builders, so the LOCAL value is what the builders bind in the
    # home tenant and the FOREIGN value is what they bind in the away tenant, taken only after both preparations.
    prepared = seeded(op, home, transport)
    foreign_prepared = seeded(op, away, transport)
    local = slot_value(converter, selector, kind, prepared, home)
    foreign = slot_value(converter, selector, kind, foreign_prepared, away)
    assert str(foreign) != str(local), (op.key, selector, local, foreign)
    missing = "d07-missing" if converter == "slug" else UUID(int=MISSING) if converter == "uuid" else MISSING
    organization_page = op.bare_name.startswith("organization-public-page-")
    if organization_page:  # a platform-host surface, as in the organization page census
        client = platform_host(client)
    if organization_page and transport == "native":  # governance is never delegated to a device: the owner is refused too
        refused = send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query)
        assert answer(refused) == (403, "permission_denied")
    elif not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for world in (home, away) for row in world.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign, missing):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, query=prepared.query,
                                  bindings={**prepared.bindings, selector: target}))
        assert retained() == before
    from tests.census.inv_lanes_D07 import slot_override
    override = slot_override(op.key, selector, transport)  # a shard's reviewed per-route pair (1081(2), 1084(2), 1085(2))
    if override is not None:
        assert [answer(r) for r in responses] == [tuple(override[0]), tuple(override[1])], (override[2], [answer(r) for r in responses])
        return
    if staff(op):
        primary = selector in {"pk", "product_pk"} or kind == "tenant"
        expected = foreign_answer(op, transport) if primary else (404, "not_found")
        with operator_refusals(op, selector, responses), consumable_refusals(op, selector, responses):
            for response in responses:
                assert answer(response) == expected, (op.key, selector, transport, response.data)
            from tests.census.assertions_census_D07 import identical_native_refusals
            with identical_native_refusals(responses, transport):
                assert responses[0].data == responses[1].data
        return
    assert all(is_refusal(response) for response in responses), [answer(r) for r in responses]
    assert refusal_pair(responses), [(answer(r), r.data) for r in responses]
