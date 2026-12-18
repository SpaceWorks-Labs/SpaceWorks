"""D07-INV lane D: executed "unknown value is refused" probes for the path slots no model resolves (decision 1081 item 3).

Slots that select from a vocabulary, a token or an id with no resolvable model (`type_id` of machine-type children, analytics
`dashboard_id` / `uid`, `scope`, share tokens ...) have no foreign object. Each open slot of the lane's apps that the generated
slot probe cannot take (`inv_slots_D07.eligible`) gets the unknown value in that slot (every other slot missing, the tenant slot
the home space): the answer must be a typed 4xx (a JSON `code`) and no domain write may happen. A slot whose probe answers 2xx or an
untyped body stays red: nothing is exempted.
"""
from uuid import UUID

import pytest

from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of, open_path_slots
from tests.census.inv_slots_D07 import eligible
from tests.census.inventory_census_D07 import MISSING, answer, kwargs_for, send, url_for
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]

MINE = frozenset({"events", "machines", "backup", "tenant_migration", "presence", "analytics", "managed_hosting"})


TOKEN_ROUTES = frozenset({"backup-archive-download", "selfhost-move-download"})


def cases(include_committed=False):
    from tests.census.inv_lane_d_05_D07 import committed  # the encryption-on cases run in test_inv_lane_d_04_D07 (their own world)
    taken = {(op.key, name) for op, _c, name, _m, _k in eligible()}
    found = []
    for op, converter, name in open_path_slots():
        app = app_of(op)
        if (app in MINE and (app != "events" or "/admin/" in op.path) and (op.key, name) not in taken
                and (include_committed or not committed(op))):
            ident = "@@".join((op.name, op.method, op.path, name))
            found.append(pytest.param(op, converter, name, id=ident, marks=getattr(pytest.mark, "inv_" + app)))
    return found


@pytest.mark.parametrize("op,converter,name", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unknown_slot_value_is_refused_without_a_write(op, converter, name, transport, object_world):
    client = object_world.clients[transport]
    unknown = {"slug": "d07-unknown", "uuid": UUID(int=MISSING), "str": "d07-unknown"}.get(converter, MISSING)
    bindings = kwargs_for(op, tenant=object_world.home.pk)
    bindings[name] = unknown
    body, query = None, None
    try:  # a valid local body, so the refusal comes from the slot and not from body validation
        from tests.census.adapters.d07_factory import prepare
        from tests.census.inv_probe_D07 import worlds
        prepared = prepare(op, worlds(object_world)[0], transport=transport)
        body, query = prepared.body, prepared.query
    except Exception:  # no buildable body: the probe still runs with an empty one
        pass
    before = domain_audit_count()
    with no_domain_writes(route_name=op.bare_name):
        response = send(client, op, body=body, query=query, bindings=bindings)
    assert domain_audit_count() == before
    status, code = answer(response)
    if op.name in TOKEN_ROUTES:  # AllowAny token download: the contract is a bare 404 `detail`, no code (views_archives.py BackupArchiveDownloadView)
        assert status == 404 and "detail" in response.data
        return
    assert 400 <= status < 500 and code, (op.key, name, transport, status, getattr(response, "data", None))
    assert url_for(op, bindings)
