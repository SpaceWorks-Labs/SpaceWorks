"""Batch 17 event controls for the D07 HTTP role matrix."""
from contextlib import contextmanager
from dataclasses import replace

from tests.census.adapters import d07_sweep_batch17_contributions as contributions
from tests.census.adapters import d07_sweep_batch17_events as events
from tests.census.adapters import d07_sweep_batch17_judging as judging
from tests.census.adapters import d07_sweep_batch17_money as money
from tests.census.adapters.d07_sweep_batch15 import PREFIX, prepare_command, route_case


CASES = {(PREFIX + name, method) for name, method in contributions.CASES | events.CASES | judging.CASES | money.CASES}
SPONSOR = (PREFIX + judging.SPONSOR[0], judging.SPONSOR[1])
KEY_CASES = {(PREFIX + name, method) for name, method in {events.ROTATE, events.REACCEPT, ("roles-admit", "POST")}}


@contextmanager
def credential_io():
    # 1290 sweep: scope deterministic signing keys to commands that issue credentials; backend/apps/events/credentials/workflow.py:81-103,116-130 and backend/apps/events/services_registration_state.py:226-229
    from django.test import override_settings
    from tests.census.adapters.d02_family_f import credential_keys

    with override_settings():
        credential_keys()
        yield


def prepare_control(op, world, transport, *, actor=None, client=None):
    # 1290 sweep: bind the reviewed selectors, wire payload and query directly to the mounted operation; backend/apps/events/judging/views_results.py:22-25 and backend/apps/events/programme/views_insights.py:63-78
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    case = route_case(op)
    with boundary_tenant_write(world.space.pk):
        if case in contributions.CASES:
            bindings, body, query, witness = contributions.control(case, world)
        elif case in events.CASES:
            bindings, body, query, witness = events.control(case, world, op)
        elif case in judging.CASES:
            bindings, body, query, witness = judging.control(case, world, actor or world.actor)
        else:
            bindings, body, query, witness = money.control(case, world)
    if client is not None:
        world = replace(world, actor=actor, clients={**world.clients, transport: client})
    return prepare_command(op, world, transport, bindings, body, query, route_defaults=False), witness


def for_actor(op, prepared, witness, world, actor, transport, client):
    # 1290 sweep: exercise each admitted judge's own cursor; backend/apps/events/judging/views_pairwise.py:18-36,47-61
    if route_case(op) not in judging.PAIRWISE:
        return prepared, witness
    return prepare_control(op, world, transport, actor=actor, client=client)


def assert_control(op, response, witness):
    case = route_case(op)
    if (op.bare_name, op.method) not in CASES:
        return
    if case in events.CASES:
        events.assert_control(case, response.data, witness)
    elif case in contributions.CASES:
        contributions.assert_control(case, response.data, witness)
    elif case in judging.CASES:
        judging.assert_control(case, response.data, witness)
    else:
        money.assert_control(case, response.data, witness)
