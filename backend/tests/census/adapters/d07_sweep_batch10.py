"""Route-local member and membership controls for both role-matrix transports."""
from dataclasses import replace
from functools import partial

from tests.census.adapters import d07_sweep_batch10_cards as cards
from tests.census.adapters import d07_sweep_batch10_imports as imports
from tests.census.adapters import d07_sweep_batch10_memberships as memberships


CASES = cards.CASES | imports.CASES | memberships.CASES


def prepare_control(op, world, transport):
    # 1290 sweep: pass the addressed tenant, subjects and query parameters through both JWT transports; backend/apps/admin_api/views_member_memberships.py:108-116,148-165 and backend/apps/makerspaces/origin_scope.py:151-155
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in cards.CASES:
            bindings, body, witness = cards.command(case, world)
        elif case in imports.CASES:
            bindings, body, witness = imports.command(case, world)
        else:
            bindings, body, witness = memberships.command(case, world)
    if "makerspace_id" in op.path:
        bindings["makerspace_id"] = world.space.pk
    constructor = partial(_validated_body, body) if body is not None else None
    prepared = prepare(op, world, transport=transport, bindings=bindings, values=body, constructor=constructor)
    if case in memberships.QUERY_CASES:
        prepared = replace(prepared, query={"makerspace_id": world.space.pk, "id": witness.pk})
    return prepared, witness


def assert_control(op, prepared, response, witness):
    case = op.bare_name, op.method
    if case in cards.CASES:
        cards.assert_control(case, response, witness)
    elif case in imports.CASES:
        imports.assert_control(case, response, witness)
    elif case in memberships.CASES:
        memberships.assert_control(case, prepared, response, witness)
