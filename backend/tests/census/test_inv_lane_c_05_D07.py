"""Lane C signed-callback slot probe (D07 inventory, obligation 1; decision 1081(3): a slot with no foreign object).

The Slack, Mattermost, Discord and WhatsApp Meta callbacks are anonymous, signed, non-account protocols addressed by
`makerspace_id`: the signature is the authority and every tenant holds its own secrets (`inv_lane_c_08_D07`, test-only values).
The HOME-signed request is admitted (declared 200, inside a rolled-back savepoint); the SAME signed request re-addressed to a
foreign tenant's id (whose secrets differ) and to a missing id must be refused with the reviewed typed 4xx pair of the route, with
no domain write and no row change. Both transports name the same anonymous protocol (the client carries no account), so the
pinned case id is the one shared by the browser and the native parametrization. Pins: `inv_lane_c_01_D07.record`.
"""
import pytest
from django.db import transaction

from tests.census import inv_lane_c_01_D07 as shard
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_c_08_D07 import WEBHOOKS, environment, send
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, pinned, qualifying
from tests.census.inv_probe_D07 import worlds
from tests.census.inventory_census_D07 import answer, operations
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_c]


def cases():
    def ident(op):
        return case_id(op, WEBHOOKS[(op.bare_name, op.method)].selector)
    chosen = [op for op in operations() if (op.bare_name, op.method) in WEBHOOKS and ident(op) not in pinned("slots")]
    if not qualifying(lane="c"):
        keep = shard.pinned_ids()
        chosen = [op for op in chosen if ident(op) in keep]
    return [pytest.param(op, id=ident(op), marks=[getattr(pytest.mark, "inv_" + app_of(op))]) for op in chosen]


@pytest.mark.parametrize("op", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_c_signed_callback_is_bound_to_its_tenant(op, transport, object_world, settings):
    environment(op, settings)
    home, away = worlds(object_world)
    hook = WEBHOOKS[(op.bare_name, op.method)]
    context = hook.seed(home.space)
    hook.seed(away.space)
    def call(space_id):
        return send(op, hook, context, space_id)

    from tests.census.assertions_census_D07 import rollback_block
    with rollback_block():
        admitted = call(hook.value(home.space))
        transaction.set_rollback(True)
    assert admitted.status_code == hook.status, (op.key, admitted.status_code, getattr(admitted, "data", admitted.content))
    foreign_answer, missing_answer, source = hook.pair
    before = domain_audit_count()
    with no_domain_writes(route_name=op.bare_name):
        foreign, missing = call(hook.value(away.space)), call(hook.missing)
    assert domain_audit_count() == before
    assert [answer(foreign), answer(missing)] == [foreign_answer, missing_answer], (source, answer(foreign), answer(missing))
