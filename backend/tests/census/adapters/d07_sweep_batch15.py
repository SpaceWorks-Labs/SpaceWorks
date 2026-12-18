"""Integrate batch 15's live state with the shared D07 request and role checks."""
from dataclasses import replace
from functools import partial

from tests.census.adapters import d07_sweep_batch15_admission as admission
from tests.census.adapters import d07_sweep_batch15_credentials as credentials
from tests.census.adapters import d07_sweep_batch15_events as events


PREFIX = "events-programme-admin-"
CASES = {(PREFIX + name, method)
         for name, method in admission.CASES | credentials.CASES | events.CASES if name != events.EQUIPMENT}
CASES.add((events.EQUIPMENT, "GET"))
IO_CASES = {(PREFIX + name, method) for name, method in {
    credentials.PRINT, credentials.PNG, credentials.REISSUE, credentials.REVOKE, (admission.RSVP, "POST"),
}}


def route_case(op):
    return op.bare_name.removeprefix(PREFIX), op.method


def io(op):
    return credentials.io(route_case(op))


def prepare_command(op, world, transport, bindings, body, query, *, route_defaults=True):
    # 1290 sweep: bind the prebuilt aggregate and validate its actual wire body; backend/apps/events/hackathons/api_base.py:66-73 and backend/apps/events/views_checkin_lists.py:73-87
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    constructor = partial(_validated_body, body) if body is not None else None
    # 1290 sweep: let a fully seeded event opt out of legacy round and child synthesis; backend/apps/events/judging/views_pairwise.py:39-61
    prepared = prepare(op, world, transport=transport, bindings=bindings, values=body,
                       constructor=constructor, seed_family=False, route_defaults=route_defaults)
    return replace(prepared, query=query) if query is not None else prepared


def prepare_control(op, world, transport):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    case = route_case(op)
    with boundary_tenant_write(world.space.pk):
        if case in admission.CASES:
            bindings, body, query, witness = admission.control(case, world)
        elif case in credentials.CASES:
            bindings, body, query, witness = credentials.control(case, world)
        else:
            bindings, body, query, witness = events.control(case, world)
    return prepare_command(op, world, transport, bindings, body, query), witness


def for_actor(op, prepared, witness, world, actor, transport, client, refuse):
    # 1290 sweep: prove private-row concealment before giving each admitted actor their own review or campaign; backend/apps/events/hackathons/views_review.py:71-81, review_workflow.py:103-105 and programme/broadcast_draft.py:25-28
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.inventory_census_D07 import MISSING, answer

    case = route_case(op)
    if case not in events.CAMPAIGNS and case[0] != admission.REVIEWS:
        return prepared, witness
    selector = "campaign_id" if case in events.CAMPAIGNS else "review_id"
    hidden = refuse(client, prepared)
    missing = refuse(client, replace(prepared, bindings={**prepared.bindings, selector: MISSING}))
    assert answer(hidden) == answer(missing) == (404, "not_found")
    assert hidden.data == missing.data
    with boundary_tenant_write(world.space.pk):
        if case in events.CAMPAIGNS:
            bindings, body, query, witness = events.campaign_control(case, witness.event, actor)
        else:
            bindings, body, witness = admission.for_reviewer(case[1], world, witness, actor)
            query = None
    local = replace(world, actor=actor, clients={**world.clients, transport: client})
    return prepare_command(op, local, transport, bindings, body, query), witness


def assert_control(op, prepared, response, witness, actions):
    if (op.bare_name, op.method) not in CASES:
        return
    case = route_case(op)
    if case in admission.CASES:
        admission.assert_control(case, response.data, witness)
    elif case in credentials.CASES:
        credentials.assert_control(case, prepared.body, response, witness)
    elif case in events.CASES:
        events.assert_control(case, prepared.body, response.data, witness, actions)
