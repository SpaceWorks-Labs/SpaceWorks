"""Adapt existing authorized command builders to the race census request contract."""

from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from urllib.parse import urlsplit

from django.urls import resolve
from rest_framework.test import APIClient

from tests.census.adapters import d07_generated_sweep as sweep
from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.assertions_census_D07 import success_contract
from tests.census.inventory_census_D07 import send
from tests.flows.route_enum import normalise
from tests.stage4.helpers import bearer_client
from tests.write_admission_census import known
from tests.write_admission_census.body_overrides import ANY_HOST, ANY_SERVER, BODY_OVERRIDES
from tests.write_admission_census.family_builders import PAYMENT_RAIL_CASES, payment_rail_request
from tests.write_admission_census.race import AdmissionRequest
from tests.write_admission_census.station_builders import KIOSK_CASES, kiosk_request


def reviewed_request(key, variant, monkeypatch, settings):
    if key in KIOSK_CASES:
        actor, path, body, tenant_id, dispatch, status = kiosk_request(key, settings, monkeypatch)
        return AdmissionRequest(actor, path, body, tenant_id, status, dispatch)
    if key in PAYMENT_RAIL_CASES:
        actor, path, tenant, client = payment_rail_request(key, monkeypatch)
        body, status, failed_id = {}, 200, None
    else:
        actor, path, body, tenant, status, failed_id = known.build_request(key, variant, monkeypatch, settings)
        client = bearer_client(actor, recent=True) if actor is not None else APIClient()
    route_path = urlsplit(path).path
    match = resolve(route_path)
    mounted_key = f"path:{normalise(match.route)}" if key[0].startswith("path:") else match.url_name
    assert mounted_key == key[0], (key, path)
    dispatch = (partial(client.get, path, body) if key[1] == "GET"
                else partial(getattr(client, key[1].lower()), path, body, format="json"))
    return AdmissionRequest(actor, route_path, body, tenant, status, dispatch, failed_id)


def _command_request(op, world, command, client=None, actor=None):
    match = resolve(command.path)
    assert match.func is op.callback, (op.key, command.path)
    if change := BODY_OVERRIDES.get((op.bare_name, op.method)):
        command = replace(command, body=change(world, dict(command.body), match.kwargs))
    dispatch = partial(send, client or command.client, op, body=command.body,
                       bindings=command.bindings, query=command.query)
    return AdmissionRequest(actor or world.actor, command.path, command.body, world.space.pk,
                            success_contract(op)[0], dispatch)


def _example_values(example):
    """Keep body facts with no fixture-dependent object selectors or credentials."""
    excluded = {"id", "ids", "pk", "user", "makerspace", "product", "operation_id", "expected_version"}
    return {key: value for key, value in example.items()
            if key not in excluded and not key.endswith(("_id", "_ids", "_token"))
            and isinstance(value, (str, bool, int, float, type(None)))}


@contextmanager
def generated_request(case, role_world, settings, monkeypatch):
    from tests.census.test_role_matrix_census_D07 import COMMITTED_PAYOUT_ROUTES, refresh_reauth

    op = case.operation
    if (op.bare_name, op.method) in ANY_HOST:
        monkeypatch.setattr("apps.makerspaces.hosting.host_is_allowed", lambda _host: True)
    if (op.bare_name, op.method) in ANY_SERVER:
        monkeypatch.setattr("apps.tenant_migration.selfhost_move.check_server_can_move", lambda _space: None)
    home = role_world.home
    world = from_objects(home, role_world.actors["space_manager"], role_world.base.rows[home.pk], role_world.base.clients)

    if case.committed and op.bare_name in COMMITTED_PAYOUT_ROUTES:
        from tests.census.adapters.d02_construction_keys import construction_keys
        from tests.census.inv_lane_c_02_D07 import payout_family

        with construction_keys(home):
            payout_family(op, world)
            yield _command_request(op, world, prepare(op, world))
        return
    if case.source == "OpenAPI example":
        refresh_reauth(role_world)
        command = prepare(op, world, values=_example_values(case.example))
        yield _command_request(op, world, command)
        return
    if case.source == "D07 object fixture":
        from tests.census.inv_lane_a_07_D07 import environment as storage_double
        from tests.census.inv_lane_c_03_D07 import environment, pre_state
        from tests.census.test_inv_lane_c_02_D07 import minted_token

        refresh_reauth(role_world)
        environment(op, settings, monkeypatch)
        storage_double(op, monkeypatch)
        pre_state(op, world)
        command = prepare(op, world)
        minted_token(op, command, world)
        yield _command_request(op, world, command)
        return
    with sweep.sweep_world(op, world, "browser", role_world, settings) as (command, _storage):
        client = sweep.control_client(op, role_world, "browser")
        actor = next(role_world.actors[slug] for slug, pair in role_world.transports.items() if pair["browser"] is client)
        yield _command_request(op, world, command, client, actor)


@contextmanager
def committed_request(case, settings, fixtures, monkeypatch):
    if case.source == "D07 role matrix":
        from tests.census.test_role_matrix_census_D07 import build_role_matrix_world

        role_world = build_role_matrix_world(fixtures.getfixturevalue("committed_world"))
        with generated_request(case, role_world, settings, monkeypatch) as request:
            yield request
        return

    from tests.census.adapters import d02_dispatch, d09_factory
    from tests.census.adapters.d09_factory import FactoryOperation
    from tests.census.adapters.d09_mounts import mount_inputs
    from tests.census.adapters.d09_worlds import new_programme_world, programme_operation
    from tests.census.fixtures_census_D02 import seed_context

    op = case.operation
    adapted = FactoryOperation(op.path, op.method, op.cls, op.callback, op.name, op.bare_name, op.key)
    with seed_context(transactional=True):
        if case.source == "D02 family":
            from tests.census.adapters.d02_preparation import FactoryOperation as D02Operation

            from cryptography.fernet import Fernet

            # As the D02 census fixture builds it: the saved-details vault has a key, and the applicant's own
            # application routes start without a participant.
            settings.ACCOUNT_SAVED_DETAILS_ENABLED, settings.ACCOUNT_PII_KEY_BROKER = True, "local"
            settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
            settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
            world = d02_dispatch.seeded_world(
                active_event=adapted.view_key.startswith("apps.events.mentoring."),
                admission_owner=adapted.view_key.startswith("apps.events.hackathons.views_application."))
            d02_op = D02Operation(op.path, op.method, adapted.view_key, op.callback, op.name)
            command = d02_dispatch.prepare(d02_op, world, "browser")
            path = command.prepared.url
            assert resolve(path).func is op.callback, (op.key, path)
            status = success_contract(op)[0]
            if adapted.view_key.startswith("apps.events.hackathons.views_application.") and status == 201:
                # `201 if created else 200`: this world already holds the draft the command names.
                status = 200 if command.body.get("expected_version") else 201
            yield AdmissionRequest(world.actor, path, command.body, world.space.pk, status, command.send)
        else:
            from tests.census.adapters.d09_event_mounts import owns_event_mount

            isolated = owns_event_mount(adapted) or programme_operation(adapted)
            world = new_programme_world(adapted) if isolated else d09_factory.seeded_world()
            with mount_inputs(adapted, world) as (bindings, values):
                command = d09_factory.prepare_operation(adapted, world, bindings=bindings, values=values)
                bound = resolve(command.url)
                assert bound.func is op.callback, (op.key, command.url)
                dispatch = partial(send, world.clients["browser"], op, body=command.body, bindings=bound.kwargs)
                yield AdmissionRequest(world.actor, command.url, command.body, world.space.pk,
                                       success_contract(op)[0], dispatch)
