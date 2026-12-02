"""Lane C vocabulary / token slot probes (D07 inventory, obligation 1; decisions 1081(3) and 1084(4)).

A slot that names a code-defined vocabulary (`report_key`, `provider`, `domain`, `area`, `kind`, `channel`, `section`, `page`,
`target_type`, `field_key`, `generation`, `phone_number_id`), a one-time token (`token`, `public_code`, `public_token`, `intent_id`,
`session_id`) or an OIDC/hosted slug has no foreign object. It is discharged by an EXECUTED "unknown value is refused" probe: a valid
LOCAL command is built (the same factory and builders), then the slot takes a value no vocabulary or token can hold; the answer must
be a typed 4xx (status 400-499 with a `code` or `detail`), the request must not be an unhandled 5xx, and no domain write may happen.
Pins: `inv_lane_c_01_D07.record` (kind `lane_c_slots`, case id = `name@@METHOD@@path@@slot`).
"""
from uuid import UUID

import pytest

from tests.census import inv_lane_c_01_D07 as shard
from tests.census.inv_lane_c_02_D07 import VOCABULARY
from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, pinned, qualifying
from tests.census.inv_probe_D07 import worlds
from tests.census.inventory_census_D07 import MISSING, PARAM, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_c]

def items():
    return [(op, converter, selector) for op in operations() if app_of(op) in shard.APPS and not shard.committed(op)
            for converter, selector in PARAM.findall(op.path) if selector in VOCABULARY]


def ident(item):
    return case_id(item[0], item[2])


def cases():
    chosen = [item for item in items() if ident(item) not in pinned("slots")]
    if not qualifying(lane="c"):
        keep = shard.pinned_ids()
        chosen = [item for item in chosen if ident(item) in keep]
    return [pytest.param(*item, id=ident(item), marks=[getattr(pytest.mark, "inv_" + app_of(item[0]))]) for item in chosen]


@pytest.mark.parametrize("op,converter,selector", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_c_unknown_vocabulary_or_token_value_is_refused(op, converter, selector, transport, object_world, settings, monkeypatch):
    from tests.census.inv_lane_c_03_D07 import environment
    environment(op, settings, monkeypatch)
    home, _away = worlds(object_world)
    client = object_world.clients[transport]
    unknown = UUID(int=MISSING) if converter == "uuid" else MISSING if converter == "int" else "d07-unknown-value"
    from tests.census.inv_lane_c_08_D07 import WEBHOOKS, environment as webhook_environment, send as webhook_send
    hook = WEBHOOKS.get((op.bare_name, op.method))
    if hook is not None:  # a signed callback: the HOME-signed request with ONE path value replaced (anonymous, signed protocol)
        webhook_environment(op, settings)
        context = hook.seed(home.space)
        before = domain_audit_count()
        with no_domain_writes(route_name=op.bare_name):
            response = webhook_send(op, hook, context, hook.value(home.space), {selector: unknown})
    else:
        prepared = prepare(op, home, transport=transport)
        before = domain_audit_count()
        with no_domain_writes(route_name=op.bare_name):
            response = send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: unknown})
    assert domain_audit_count() == before
    data = getattr(response, "data", None)
    assert 400 <= response.status_code < 500, (op.key, selector, transport, response.status_code, data)
    assert isinstance(data, dict) and ("code" in data or "detail" in data or selector in data), (op.key, selector, transport, data)  # `selector in data`: a typed field-keyed 400
    assert answer(response)[0] != 200
