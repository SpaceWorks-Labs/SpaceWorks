"""Reuse the booking edit flows and the pinned member machine controls."""

from functools import lru_cache, partial
from types import SimpleNamespace

import pytest
from django.urls import resolve, reverse

from tests.stage4.helpers import bearer_client
from tests.write_admission_census.race import AdmissionRequest


@lru_cache(maxsize=1)
def booking_cases():
    from tests.flows.test_sweep_states_bookings_gmach import MODULES

    return {(route.name, route.method): (module, route) for module in MODULES for route in module.ROUTES
            if route.method != "GET" and route.audit and route.standing in {"private", "owner", "account"}}


@lru_cache(maxsize=1)
def machine_cases():
    from tests.flows.test_sweep_states_member_gm2x import EXPECTED, ROUTES

    cases = {}
    for name, method, spec, kind, states, body in ROUTES:
        for state in states:
            outcome = (EXPECTED or {}).get(f"{name}|{method}|{state}")
            if outcome is None or not (200 <= outcome[0] < 300 and outcome[1] is None):
                continue
            if state in {"cancelled", "closed", "ended", "retired"}:
                continue  # The control must execute the command, not repeat it on a terminal row.
            cases[name, method] = (spec, kind, state, body, outcome[0])
            break
    return cases


@pytest.fixture(scope="module")
def admission_booking_world(django_db_setup, django_db_blocker):
    from tests.bookings.route_support_cx11b_g1 import world
    from tests.census.fixtures_census_D02 import seed_context

    with django_db_blocker.unblock(), seed_context():
        yield world(None, False)


@pytest.fixture(scope="module")
def admission_machine_world(django_db_setup, django_db_blocker):
    from tests.census.fixtures_census_D02 import seed_context
    from tests.flows.sweep_tenancy_member_support_gm2x import member_worlds

    with django_db_blocker.unblock(), seed_context():
        yield member_worlds()


def _browser_actor(client):
    actor = client.handler._force_user
    assert actor is not None, "The flow needs an authenticated person fixture"
    return actor


def prepare_booking(op, shared, monkeypatch):
    from tests.bookings.route_support_cx11b_g1 import send

    module, route = booking_cases()[op.bare_name, op.method]
    for row in (shared.tenant, shared.actor, shared.member, shared.room, shared.booking, shared.membership):
        row.refresh_from_db()
    world = SimpleNamespace(**vars(shared))
    world.route, world.kwargs, world.body, world.off, world.foreign_off = route, dict(shared.kwargs), {}, {}, {}
    module.setup(world, monkeypatch)
    path = reverse(op.name, kwargs=world.kwargs)
    assert resolve(path).func is op.callback, (op.key, path)
    world.url = path + getattr(world, "query_suffix", "")
    world.body = world.body() if callable(world.body) else world.body
    actor = _browser_actor(world.client)
    world.client = bearer_client(actor, recent=True)
    return AdmissionRequest(actor, path, world.body, world.tenant.pk, route.status,
                            partial(send, world, world.client))


def prepare_machine(op, shared):
    from tests.flows.sweep_tenancy_support_gmach import home_of, resolve as resolve_tokens, send
    from tests.flows.test_sweep_states_member_gm2x import _put_in

    home, _foreign, tokens, client, _staff = shared
    spec, kind, state, body, status = machine_cases()[op.bare_name, op.method]
    _put_in(kind, state, tokens)
    kwargs = resolve_tokens(home_of(spec), tokens)
    path = reverse(op.name, kwargs=kwargs)
    assert resolve(path).func is op.callback, (op.key, path)
    payload = body(tokens)
    actor = _browser_actor(client)
    dispatch = partial(send, bearer_client(actor, recent=True), op.name, op.method, kwargs, payload)
    return AdmissionRequest(actor, path, payload, home.w.space.pk, status, dispatch)
