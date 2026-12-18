"""Lane B API-client (HMAC) slot probes: the three `integration-*` server reads (obligation 1, decision 1081 (1)).

These routes authenticate a SERVER client by signed headers, not a person, so the shared JWT probes answer 401. Here the home
space owns a real API client (scopes events/participants/orders read), signed through the production HMAC middleware (the helper
of tests/apiclients). Per route: the HOME read of a local object is admitted (200), then ONE id is replaced by an object of the
OTHER space and by a missing id; both answers must be the same typed 404 (status and body).
Pins: key `lane_b_signed` (inv_lane_b_01_D07 recorder); one transport (the client is the only caller).
"""
from uuid import uuid4

import pytest

from tests.census import inv_lane_b_01_D07 as shard
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inventory_census_D07 import MISSING, operations

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_b, pytest.mark.inv_events]

ROUTES = (("integration-event-detail", "/api/v1/events/{}/", "event"),
          ("integration-event-participants", "/api/v1/events/{}/participants/", "event"),
          ("integration-order-detail", "/api/v1/events/orders/{}/", "order"))


def operation(name):
    return next(op for op in operations() if op.bare_name == name and op.method == "GET")


def parameters():
    result = []
    for name, template, kind in ROUTES:
        ident = case_id(operation(name), "pk")
        if qualifying(lane="b") or ident in shard.pinned_ids("lane_b_signed"):
            result.append(pytest.param(template, kind, id=ident))
    return result


@pytest.fixture
def api_world(settings):
    from cryptography.fernet import Fernet
    from apps.events.models import EventOrder
    from tests.apiclients.test_staff_reads_lane_f import issue
    from tests.events.orders_helpers import l6_space, place, ticketed_event, verified

    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.APICLIENT_REQUIRE_NONCE = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    rows = {}
    for tag in ("home", "away"):
        space = l6_space("d07b-api-" + tag + "-" + uuid4().hex[:6])
        space.enabled_features = sorted({*space.enabled_features, "events.api_read"})
        space.save(update_fields=["enabled_features"])
        _space, event, _staff, ticket = ticketed_event(space, amount=8)
        placed = place(verified("d07b-buyer-" + tag + "-" + uuid4().hex[:6]), event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
        assert placed.status_code in (200, 201), placed.data
        rows[tag] = {"event": event.pk, "order": EventOrder.objects.get(makerspace=space).pk, "space": space}
    client, secret = issue(rows["home"]["space"], ["events:read", "participants:read", "orders:read",
                                                   "participants:attendance:read"])
    return rows, client, secret


@pytest.mark.parametrize("template,kind", parameters())
def test_lane_b_integration_read_conceals_a_foreign_and_missing_id(template, kind, api_world):
    from tests.apiclients.test_staff_reads_lane_f import read
    rows, client, secret = api_world
    local = read(client, secret, template.format(rows["home"][kind]))
    assert local.status_code == 200, (template, local.status_code, local.content[:200])
    foreign = read(client, secret, template.format(rows["away"][kind]))
    missing = read(client, secret, template.format(MISSING))
    assert foreign.status_code == missing.status_code == 404, (foreign.status_code, missing.status_code)
    assert foreign.content == missing.content, (foreign.content, missing.content)
