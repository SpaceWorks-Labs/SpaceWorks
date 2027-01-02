"""AZEVT: events staff commands authorize the caller BEFORE they read the body (decisions 593, 733, 1069, 1169).

One representative route per fixed pattern; the sweep (tests/flows/test_sweep_events.py) proves the same order on every
route. For each route:
* a machine-manager staff row (staff standing, no event action) gets 403 `permission_denied`;
* a plain member holds no staff standing, so it gets the 404 `not_found` a missing id gets (decisions 733, 1204);
* a manager of another space gets the SAME 404 `not_found` for a real id and a missing id (no existence oracle);
* an anonymous caller gets the route's 401 `not_authenticated`;
* the own manager's invalid body is 400, so the 403 above is not a vacuous refusal;
* the own manager's valid body succeeds (routes where a valid body is cheap to build).
"""
import json
import uuid

import pytest
from rest_framework.test import APIClient

from tests.flows.test_sweep_events import MISSING, _client, _ids, _path, _world

pytestmark = pytest.mark.django_db

OP = "33333333-3333-4333-8333-333333333333"
SHAPES = [
    ("stage-forms: authorized_body", "admin-event-stage-form-publish", "POST"),
    ("stage-forms: shortlist permission", "admin-event-stage-shortlist", "POST"),
    ("website: target_for before the serializer", "admin-event-website-release", "POST"),
    ("series website: target_for before the serializer", "admin-series-website-delay", "POST"),
    ("booking: authorized_event before the serializer", "admin-event-booking-link", "POST"),
    ("workshop machines: authorized_workshop_event", "admin-event-workshop-machines", "POST"),
    ("judging: manager permission", "events-programme-admin-tracks-list", "POST"),
    ("judging: judge permission", "events-programme-admin-judge-assignments-score", "POST"),
    ("judging: Event Manager only", "events-programme-admin-results-finalize", "POST"),
    ("judging: money recorder", "events-programme-admin-deposits-settle", "POST"),
    ("certificates: bulk issue", "events-programme-admin-certificates-bulk", "POST"),
    ("credentials: rotate", "events-programme-admin-registrations-credential-rotate", "POST"),
    ("library: copy to event", "events-programme-tenant-admin-copy-to-event", "POST"),
    ("library: artwork reserve", "events-programme-library-artwork-reserve", "POST"),
    ("certificates: publication policy", "events-programme-admin-certificate-publication-policy", "POST"),
]


# Decisions 733 and 1204: a plain member holds no staff standing, so every staff event route answers it 404, byte-identical
# to a missing id; only a caller WITH staff standing but without the action (the machine manager) gets 403.
NEEDS_MODULES = {"admin-event-booking-link", "admin-event-workshop-machines"}


def _world_for(name):
    world = _world()
    if name in NEEDS_MODULES:  # the module gate answers first (decision 448/673): switch the domains on
        space = world["a"]
        space.enabled_modules = sorted(set(space.enabled_modules or []) | {"bookings", "machines"})
        space.save(update_fields=["enabled_modules"])
    return world


def _send(client, key, values, body=None, header=True):
    body = {"operation_id": OP, "expected_version": 0} if body is None else body
    extra = {"HTTP_IDEMPOTENCY_KEY": str(body.get("operation_id", OP))} if header else {}
    response = client.generic(key[1], _path(key, values), json.dumps(body), content_type="application/json", **extra)
    data = response.data if isinstance(getattr(response, "data", None), dict) else {}
    return response.status_code, data.get("code") if response.status_code >= 400 else None


@pytest.mark.parametrize("label,name,method", SHAPES, ids=[s[0] for s in SHAPES])
def test_caller_without_standing_is_refused_before_the_body_is_read(label, name, method):
    key = (name, method)
    world = _world_for(name)
    ids = _ids(key, world)
    for who in ("member", "machine"):
        # `{}` is an invalid body for every route here: a 400 would mean the body was read first.
        want = (404, "not_found") if who == "member" else (403, "permission_denied")
        assert _send(_client(world[who]), key, ids, body={}, header=False) == want, (label, who)
    assert _send(_client(None), key, ids, body={}, header=False) == (401, "not_authenticated"), label


@pytest.mark.parametrize("label,name,method", SHAPES, ids=[s[0] for s in SHAPES])
def test_foreign_manager_gets_the_same_404_for_a_real_and_a_missing_id(label, name, method):
    key = (name, method)
    world = _world_for(name)
    ids = _ids(key, world)
    missing = {k: (MISSING if isinstance(v, int) else v) for k, v in ids.items()}
    missing["makerspace_slug"] = "no-such-space"
    foreign = _client(world["foreign"])
    real, absent = _send(foreign, key, ids, body={}, header=False), _send(foreign, key, missing, body={}, header=False)
    assert real == absent == (404, "not_found"), (label, real, absent)


@pytest.mark.parametrize("label,name,method", SHAPES, ids=[s[0] for s in SHAPES])
def test_own_manager_with_an_invalid_body_still_gets_400(label, name, method):
    key = (name, method)
    world = _world_for(name)
    status, _code = _send(_client(world["own"]), key, _ids(key, world), body={"operation_id": OP, "bogus": 1})
    assert status == 400, label


def test_own_manager_valid_body_succeeds_on_the_publication_policy():
    key = ("events-programme-admin-certificate-publication-policy", "POST")
    world = _world()
    body = {"operation_id": str(uuid.uuid4()), "expected_version": world["event"].version, "enabled": False,
            "certificate_ids": []}
    assert _send(_client(world["own"]), key, _ids(key, world), body=body) == (200, None)


def test_own_manager_valid_body_succeeds_on_a_track_definition():
    from apps.events.hackathons.admission_models import HackathonConfig
    key = ("events-programme-admin-tracks-list", "POST")
    world = _world()
    HackathonConfig.objects.create(event=world["event"], enabled=True)
    body = {"operation_id": str(uuid.uuid4()), "expected_version": 0, "name": "AZEVT track"}
    assert _send(_client(world["own"]), key, _ids(key, world), body=body) == (201, None)


def test_series_action_authorizes_before_validating_the_body():
    world = _world()
    url = f"/api/v1/admin/event-series/{world['series'].pk}/publish/"
    for who, want in (("member", (404, "not_found")), ("machine", (403, "permission_denied"))):  # 1204
        response = _client(world[who]).post(url, {"unexpected": 1}, format="json")
        assert (response.status_code, response.data["code"]) == want, who
    foreign = _client(world["foreign"]).post(url, {"unexpected": 1}, format="json")
    absent = _client(world["foreign"]).post(f"/api/v1/admin/event-series/{MISSING}/publish/", {"unexpected": 1},
                                            format="json")
    assert (foreign.status_code, foreign.data["code"]) == (absent.status_code, absent.data["code"]) == (404, "not_found")


def test_loan_context_write_authorizes_before_validating_the_body():
    from tests.account_split.sweep_g2_helpers import staff_user
    from tests.events.test_loan_context_api import setup_context
    space, _req, _product, _event, _manager_client, url = setup_context()
    from tests.test_request_workflow import make_space
    other = make_space("event-context-azevt-other")
    outsider = staff_user(other, "azevt-outsider")
    plain = staff_user(space, "azevt-plain", staff_role="machine_manager")  # staff standing, no accept_request
    for verb in ("put", "delete"):
        denied = getattr(_client(plain), verb)(url, {"junk": True}, format="json")
        assert (denied.status_code, denied.data["code"]) == (403, "permission_denied"), verb
        hidden = getattr(_client(outsider), verb)(url, {"junk": True}, format="json")
        assert (hidden.status_code, hidden.data["code"]) == (404, "not_found"), verb
    invalid = _manager_client.put(url, {"junk": True}, format="json")
    assert invalid.status_code == 400
