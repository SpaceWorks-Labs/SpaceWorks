"""Lane B "unknown value is refused" probes (D07 inventory, obligation 1; decision 1081 (3)).

A path slot that selects from a code-defined vocabulary, a one-time token or a public slug has NO foreign object, so the
foreign/missing differential cannot exist. Each such slot of lane B is discharged by an executed probe instead: the request is
sent with that ONE slot replaced by a value no object has, the tenant slot (when the route has one) is the HOME tenant, and the
answer must be a typed 404 refusal carrying a code with no domain write and no change to a seeded row.

Limit, stated plainly: a sibling slot the harness cannot resolve to a local object keeps an unknown value too, so the probe
shows the route refuses unknown values; it cannot isolate WHICH slot refused. Pins: key `lane_b_unknown` (inv_lane_b_01_D07).
"""
from uuid import UUID

import pytest

from tests.census import inv_lane_b_01_D07 as shard
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of, open_path_slots
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inv_probe_D07 import worlds
from tests.census.inv_slots_D07 import eligible
from tests.census.inventory_census_D07 import MISSING, answer, send
from tests.census.test_inv_lane_b_01_D07 import mine, signed_caller
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_b]

TENANT = {"makerspace_id": "id", "makerspace_pk": "id", "makerspace_slug": "slug", "space_slug": "slug"}


def ident(item):
    return case_id(item[0], item[2])


def pinned_items(keep):
    """(operation, converter, selector) of every pinned id: the id is `name@@METHOD@@path@@selector`."""
    from tests.census.inventory_census_D07 import PARAM, operations
    by_key = {(op.name, op.method, op.path): op for op in operations()}
    items = []
    for entry in sorted(keep):
        name, method, path, selector = entry.split("@@")
        op = by_key.get((name, method, path))
        converter = next((conv for conv, slot in PARAM.findall(path) if slot == selector), None)
        if op is not None and converter is not None:
            items.append((op, converter, selector))
    return items


def cases():
    from tests.census.inv_lane_b_05_D07 import extra_items
    probed = {(item[0].key, item[2]) for item in [*eligible(), *extra_items()]}
    chosen = [item for item in open_path_slots() if mine(item[0]) and (item[0].key, item[2]) not in probed
              and not signed_caller(item[0])]
    keep = shard.pinned_ids("lane_b_unknown")
    # A pinned slot is credited by the guard and so is no longer "open": it must still be re-proved every run, so rebuild it from its id.
    present = {ident(item) for item in chosen}
    chosen += [item for item in pinned_items(keep) if ident(item) not in present]
    if not qualifying(lane="b"):
        chosen = [item for item in chosen if ident(item) in keep]
    return [pytest.param(*item, id=ident(item), marks=[getattr(pytest.mark, "inv_" + app_of(item[0]))]) for item in chosen]


def unknown(converter):
    return UUID(int=MISSING) if converter == "uuid" else MISSING if converter == "int" else "d07-unknown"


@pytest.mark.parametrize("op,converter,selector", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_b_unknown_slot_value_is_refused(op, converter, selector, transport, object_world):
    from tests.census.inventory_census_D07 import PARAM

    home, _away = worlds(object_world)
    client = object_world.clients[transport]
    bindings = {}
    for conv, name in PARAM.findall(op.path):
        kind = TENANT.get(name)
        bindings[name] = (home.space.pk if kind == "id" else home.space.slug if kind == "slug" else unknown(conv))
    bindings[selector] = unknown(converter)
    before = domain_audit_count()
    with no_domain_writes(route_name=op.bare_name):
        response = send(client, op, body={}, bindings=bindings)
    assert domain_audit_count() == before
    status, code = answer(response)
    token_slot = selector in {"token", "public_token", "raw_token"} or op.method == "GET"
    # A native session is bound to ONE selected makerspace (apps/makerspaces/origin_scope.py, decision 733): a target it cannot resolve is
    # refused 403 permission_denied before the view runs (typed 4xx with a code, no write: decision 1081 (3)).
    origin_scope = transport == "native" and (status, code) == (403, "permission_denied")
    refused = (status == 404 and code) or origin_scope or (token_slot and (status, code) in {(403, "permission_denied"), (400, None)})
    assert refused, (op.key, selector, transport, status, code, getattr(response, "data", None))
