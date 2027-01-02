"""D07-INV lane D qualifier: runs EVERY eligible slot / tenantless case of this lane's apps without the shared qualify flag.

The shared `inv_qualify*.flag` makes every probe module of every lane parametrize all cases while it holds `on`; with
a queue of lanes that is a hazard. This module re-uses the generated probe bodies (`test_inv_slots_D07`,
`test_inv_tenantless_D07`) unchanged and parametrizes only the lane's own apps, with the SAME case ids. Its log is turned into
pins by the record script (see the report); the regular pinned suite then re-proves each pin in the shared modules.
"""
from functools import lru_cache

import pytest

from tests.census import test_inv_slots_D07 as slots
from tests.census import test_inv_tenantless_D07 as tenantless
from tests.census.defects_census_D07 import object_marks
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_d_qualify]

MINE = frozenset({"events", "machines", "backup", "tenant_migration", "presence", "analytics", "managed_hosting"})


@lru_cache(maxsize=1)
def platform_names():
    """Superadmin-only operations: proved by `test_inv_platform_D07` (platform actor) and `test_inv_lane_d_05_D07`; the manager-driven
    probes here would be refused at the HOME control (403), which is the platform authority, not a concealment gap (decision 1085(3))."""
    from tests.census.test_inv_platform_D07 import eligible
    return frozenset(op.bare_name for op in eligible())


def mine(op):
    """The lane's apps; events only its admin route family (the member and public ones belong to lanes B and F)."""
    from tests.census.inv_lane_d_05_D07 import committed  # encryption-on routes: test_inv_lane_d_04_D07 (their own world)
    return (app_of(op) in MINE and (app_of(op) != "events" or "/admin/" in op.path) and not committed(op)
            and op.bare_name not in platform_names())


def slot_cases():
    return [pytest.param(*item, id=slots.ident(item), marks=[*object_marks(item[0], item[2]),
                                                                getattr(pytest.mark, "inv_" + app_of(item[0]))])
            for item in slots.eligible() if mine(item[0])]


def tenantless_cases():
    return [pytest.param(op, id=case_id(op), marks=getattr(pytest.mark, "inv_" + app_of(op)))
            for op in tenantless.eligible() if mine(op)]


SPONSOR_ROUTES = {"events-programme-admin-sponsors-list", "events-programme-admin-sponsors-detail"}


def _probe_sponsor_route(op, transport, object_world, *, selector=None):
    from urllib.parse import urlencode
    from uuid import uuid4

    from django.db import transaction

    from apps.accounts.programme_route_catalog import NATIVE_WEB_ONLY
    from apps.events.contributions.sponsor_workflow import save_sponsor, sponsors_for
    from tests.census.assertions_census_D07 import rollback_block
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    from tests.census.inventory_census_D07 import MISSING, answer, url_for
    from tests.census.inv_probe_D07 import worlds

    home, away = worlds(object_world)
    assert op.bare_name in NATIVE_WEB_ONLY
    events = [world.objects["events.Event"] for world in (home, away)]
    detail = op.bare_name.endswith("-detail")
    sponsors = []
    if detail:
        for event, world in zip(events, (home, away)):
            result = save_sponsor(event=event, actor=world.actor, payload={
                "label": "D07 event sponsor", "operation_id": uuid4(), "expected_version": 0,
            })
            sponsors.append(sponsors_for(event).get(pk=result["id"]))
    bindings = {"pk": events[0].pk}
    if detail:
        bindings["sponsor_id"] = sponsors[0].pk
    operation_id = str(uuid4())
    version = sponsors[0].version if detail else 0
    client = object_world.clients[transport]

    def send(path_bindings, hints):
        query = dict(hints)
        if op.method == "DELETE":
            query["expected_version"] = version
        url = url_for(op, path_bindings) + ("?" + urlencode(query) if query else "")
        if op.method == "GET":
            return client.get(url)
        payload = {} if op.method == "DELETE" else {
            "operation_id": operation_id, "expected_version": version, "label": "D07 updated sponsor",
        }
        return getattr(client, op.method.lower())(url, payload, format="json", HTTP_IDEMPOTENCY_KEY=operation_id)

    def retained():
        return ([list(sponsors_for(event).order_by("pk").values()) for event in events], domain_audit_count())

    before = retained()
    if transport == "browser":
        with rollback_block():
            control = send(bindings, {})
            assert answer(control) == ({"GET": 200, "POST": 201, "PATCH": 200, "DELETE": 204}[op.method], None)
            transaction.set_rollback(True)
    else:
        with no_domain_writes(route_name=op.bare_name):
            assert answer(send(bindings, {})) == (403, "permission_denied")
    assert retained() == before

    if selector is None:
        probes = [(bindings, {"makerspace_id": pk}) for pk in (away.space.pk, MISSING)]
    elif selector == "pk":
        probes = [({**bindings, "pk": pk}, {}) for pk in (events[1].pk, MISSING)]
    else:
        assert selector == "sponsor_id" and detail
        probes = [({**bindings, "sponsor_id": pk}, {}) for pk in (sponsors[1].pk, MISSING)]
    expected = (403, "permission_denied") if transport == "native" else (404, "not_found")
    responses = []
    for path_bindings, hints in probes:
        with no_domain_writes(route_name=op.bare_name):
            response = send(path_bindings, hints)
        assert answer(response) == expected, (op.key, transport, response.data)
        assert retained() == before
        responses.append(response)
    assert responses[0].data == responses[1].data


@pytest.mark.parametrize("op,converter,selector,model,kind", slot_cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_d_slot_case(op, converter, selector, model, kind, transport, object_world, settings):
    if op.bare_name == "admin-presence-display-players":
        settings.PUBLIC_APP_BASE_URL = "https://display.example.test"
    if op.bare_name in SPONSOR_ROUTES:
        _probe_sponsor_route(op, transport, object_world, selector=selector)
        return
    slots.test_generated_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world, settings)


@pytest.mark.parametrize("op", tenantless_cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_d_tenantless_case(op, transport, object_world, settings):
    if op.bare_name == "admin-presence-display-players":
        settings.PUBLIC_APP_BASE_URL = "https://display.example.test"
    if op.bare_name in SPONSOR_ROUTES:
        _probe_sponsor_route(op, transport, object_world)
        return
    tenantless.test_tenantless_staff_route_conceals_a_foreign_and_missing_tenant_hint(op, transport, object_world)


def sponsor_detail_operations():
    from tests.census.inventory_census_D07 import operations

    return [pytest.param(op, id=op.method) for op in operations()
            if op.bare_name == "events-programme-admin-sponsors-detail"]


@pytest.mark.parametrize("op", sponsor_detail_operations())
def test_sponsor_detail_conceals_foreign_child(op, object_world):
    _probe_sponsor_route(op, "browser", object_world, selector="sponsor_id")
