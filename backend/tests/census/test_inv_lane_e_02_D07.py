"""D07 inventory lane E: executed "UNKNOWN value is refused" probes for the path slots no model can name (decision 1081(3)).

Only this one test lives in this file: `inv_record_D07` reads it through the shard's `PIN_TESTS` and pins every passing case
under the `slots` kind, so the file must hold nothing else.
"""
import pytest

from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_probe_D07 import worlds
from tests.census.inventory_census_D07 import MISSING, answer, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_e]

APPS = frozenset({"makerspaces", "organizations", "hardware_requests", "shop", "apiclients", "payments_rail"})
BARE_BODIES = {"kiosk-station-session": {"pin": "00000000"}}  # the smallest body its serializer accepts, so the 4xx is about the slot
UNKNOWN = {"slug": "d07-unknown", "str": "d07-unknown", "uuid": None, "int": MISSING}


def vocabulary_slots():
    """Open path slots of lane E the generic foreign-object probe cannot take: the code names no model for them (a code-defined
    vocabulary, a one-time token, a public slug/handle, or an ambiguous lookup). Decision 1081(3): they are discharged by an
    executed probe that an UNKNOWN value is refused with a typed 4xx and no domain write, never exempted silently."""
    from tests.census.inv_open_sets_D07 import app_of
    from tests.census.inv_slots_D07 import base_covered, eligible
    from tests.census.inventory_census_D07 import PARAM, operations
    taken = {(item[0].key, item[2]) for item in eligible()} | base_covered()  # pins never shrink this list: a pinned case stays re-proved
    return [(op, conv, name) for op in operations() for conv, name in PARAM.findall(op.path)
            if app_of(op) in APPS and (op.key, name) not in taken]


@pytest.mark.parametrize("op,conv,name", [
    pytest.param(op, conv, name, id=op.name + "@@" + op.method + "@@" + op.path + "@@" + name) for op, conv, name in vocabulary_slots()])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unknown_value_of_a_vocabulary_slot_is_refused(op, conv, name, transport, object_world, monkeypatch):
    from uuid import UUID

    from tests.census.inv_lane_a_07_D07 import environment as storage_double
    storage_double(op, monkeypatch)  # the page-asset presign must not resolve minio:9000

    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

    home, _away = worlds(object_world)
    try:
        prepared = prepare(op, home, transport=transport)
        bindings, body, query = dict(prepared.bindings), prepared.body, prepared.query
    except UnsupportedAdapter:  # no valid local command can be built: the bare request still must refuse the unknown value
        bindings, body, query = {}, BARE_BODIES.get(op.bare_name, {}), None
    unknown = UUID(int=MISSING) if conv == "uuid" else UNKNOWN[conv]
    before = domain_audit_count()
    with no_domain_writes(route_name=op.bare_name):
        response = send(object_world.clients[transport], op, body=body, query=query, bindings={**bindings, name: unknown})
    assert domain_audit_count() == before
    status, code = answer(response)
    assert 400 <= status < 500 and code, (op.key, name, transport, status, code, getattr(response, "data", None))


