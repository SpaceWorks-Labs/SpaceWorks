"""Method-specific D07 controls built on the shared command factory."""
from contextlib import contextmanager
from dataclasses import replace
from functools import partial

from tests.census.adapters import d07_sweep_batch07_cards as cards
from tests.census.adapters import d07_sweep_batch07_community as community
from tests.census.adapters import d07_sweep_batch07_equipment as equipment
from tests.census.adapters import d07_sweep_batch07_events as events


CASES = cards.CASES | community.CASES | equipment.CASES | events.CASES


def _validated_body(body, schema, _world, options, _values, op):
    # 1290 sweep: validate the reviewed wire body with the real serializer, including the handler's PATCH semantics; backend/apps/admin_api/views_machines.py:215-219 and backend/apps/id_programmes/views.py:79-84
    from tests.census.adapters.d07_inputs import instantiate_input

    serializer = instantiate_input(schema, **{**options, "partial": op.method == "PATCH"}, data=body)
    serializer.is_valid(raise_exception=True)
    return body, serializer


def prepare_control(op, world, transport, objects):
    from tests.census.adapters.d07_factory import prepare

    case = op.bare_name, op.method
    if case == events.FINANCE:
        response = events.submitted_finance(world)
        prepared = prepare(op, world, transport=transport,
                           bindings={"pk": response.event_id, "response_id": response.pk})
        return replace(prepared, query={"revision": response.current_submitted_revision.revision}), response

    if case in cards.CASES:
        bindings, body, witness = cards.command(op, world, objects)
    elif case in community.CASES:
        bindings, body, witness = community.command(op, world)
    elif case in equipment.CASES:
        bindings, body, witness = equipment.command(op, world, objects)
    else:
        bindings, body, witness = events.command(op, world, objects)
    constructor = partial(_validated_body, body) if body is not None else None
    prepared = prepare(op, world, transport=transport, values=body, bindings=bindings, constructor=constructor)
    if case == (equipment.BOOKINGS, "GET"):
        prepared = replace(prepared, query={"machine": witness.space.machine_id})
    return prepared, witness


def for_actor(op, prepared, witness, actor, world, objects):
    # 1290 sweep: give each admitted actor a private job or an unconsumed staging reservation of their own; backend/apps/card_designs/jobs.py:152-158 and backend/apps/inventory/public_image_promotion.py:56-76
    case = op.bare_name, op.method
    if case == (equipment.IMAGE, "PUT"):
        from tests.census.adapters.d07_sweep_batch06_media import stage_cover

        return replace(prepared, body=stage_cover(witness, "items", objects)), witness
    if case in {(cards.JOBS, "GET"), cards.PHOTO}:
        return cards.for_actor(op, prepared, witness, actor, world, objects)
    return prepared, witness


@contextmanager
def restore_storage(op, objects):
    # 1290 sweep: restore deleted SDK bytes when the role matrix rolls the document row and quota back; backend/apps/machines/services.py:263-294
    if (op.bare_name, op.method) != equipment.DOCUMENT:
        yield
        return
    previous = objects.copy()
    try:
        yield
    finally:
        objects.update(previous)


def assert_control(op, prepared, response, witness, actor):
    case = op.bare_name, op.method
    if case in cards.CASES:
        cards.assert_control(op, response, witness)
    elif case in community.CASES:
        community.assert_control(op, response, witness)
    elif case in equipment.CASES:
        equipment.assert_control(op, prepared, response, witness, actor)
    elif case in events.CASES:
        events.assert_control(op, response, witness)
