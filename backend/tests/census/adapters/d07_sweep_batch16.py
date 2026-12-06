"""Integrate batch 16's route-local event fixtures into the D07 role matrix."""
from dataclasses import replace

from tests.census.adapters import d07_sweep_batch16_judging as judging
from tests.census.adapters import d07_sweep_batch16_mentoring as mentoring
from tests.census.adapters import d07_sweep_batch16_setup as setup
from tests.census.adapters.d07_sweep_batch15 import prepare_command


PREFIX = "events-programme-admin-"
CASES = {(PREFIX + name, method) for name, method in setup.CASES | judging.CASES | mentoring.CASES}
SEED_INSTALL = (PREFIX + setup.INSTALL[0], setup.INSTALL[1])


def prepare_control(op, world, transport, *, actor=None, client=None):
    # 1290 sweep: prepare the addressed state with live writers before validating the mounted command; backend/apps/events/judging/views_l21b.py:23-62 and backend/apps/events/mentoring/views_operations.py:15-59
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    actor = actor or world.actor
    case = op.bare_name.removeprefix(PREFIX), op.method
    with boundary_tenant_write(world.space.pk):
        if case in setup.CASES:
            bindings, body, query, witness = setup.control(case, world)
        elif case in judging.CASES:
            bindings, body, query, witness = judging.control(case, world, actor)
        else:
            bindings, body, query, witness = mentoring.control(case, world, actor)
    if client is not None:
        world = replace(world, actor=actor, clients={**world.clients, transport: client})
    return prepare_command(op, world, transport, bindings, body, query), witness


def for_actor(op, prepared, witness, world, actor, transport, client, refuse):
    # 1290 sweep: keep peer assignments concealed and give admitted actors their own judge, shift, claim or completed visit; backend/apps/events/judging/views_scoring.py:59-78, progress.py:100-139 and backend/apps/events/mentoring/help_workflow.py:140-179, configuration_workflow.py:126-139
    from tests.census.inventory_census_D07 import answer

    case = op.bare_name.removeprefix(PREFIX), op.method
    if case not in judging.ACTOR_CASES | mentoring.ACTOR_CASES:
        return prepared, witness
    if case == judging.LIST:
        peer_list = refuse(client, prepared)
        assert answer(peer_list) == (200, None)
        assert peer_list.data == {"count": 0, "next": None, "previous": None, "results": [],
                                 "state_counts": dict.fromkeys(("assigned", "scored", "skipped", "recused", "invalidated"), 0)}
    return prepare_control(op, world, transport, actor=actor, client=client)


def assert_control(op, prepared, response, witness):
    # 1290 sweep: require the exact addressed fixture in addition to the shared status and schema check; backend/apps/events/judging/views_scoring.py:59-78 and backend/apps/events/mentoring/views_chat_alerts.py:30-60
    if (op.bare_name, op.method) not in CASES:
        return
    case = op.bare_name.removeprefix(PREFIX), op.method
    if case in setup.CASES:
        setup.assert_control(case, response, witness)
    elif case in judging.CASES:
        judging.assert_control(case, response, witness)
    else:
        mentoring.assert_control(case, prepared, response, witness)
