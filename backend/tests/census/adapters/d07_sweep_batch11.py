"""Register batch 11 controls without changing the shared sampler's defaults."""
from dataclasses import replace
from functools import partial

from tests.census.adapters import d07_sweep_batch11_operations as operations
from tests.census.adapters import d07_sweep_batch11_people as people
from tests.census.adapters import d07_sweep_batch11_series as series
from tests.census.adapters import d07_sweep_batch11_shop as shop
from tests.census.adapters import d07_sweep_batch11_staff as staff


CASES = operations.CASES | people.CASES | series.CASES | shop.CASES | staff.CASES
WEB_ONLY = staff.PROGRAMMES | staff.ORG_CARD


def prepare_control(op, world, transport, actors, objects):
    # 1290 sweep: validate each reviewed body and bind the real URL or query selectors on either transport; backend/apps/makerspaces/origin_scope.py:151-155 and backend/apps/id_programmes/views.py:49-54
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    query = None
    if case in series.CASES:
        bindings, body, query, witness = series.command(case, world, objects)
    else:
        with boundary_tenant_write(world.space.pk):
            if case in staff.CASES:
                bindings, body, witness = staff.command(case, world, actors)
                if case == staff.UNINSTALL_PRECHECK:
                    query = {"key": witness}
            else:
                domain = next(domain for domain in (operations, people, shop) if case in domain.CASES)
                bindings, body, query, witness = domain.command(case, world)
    if "makerspace_id" in op.path:
        bindings["makerspace_id"] = world.space.pk
    constructor = partial(_validated_body, body) if body is not None else None
    prepared = prepare(op, world, transport=transport, values=body, bindings=bindings, constructor=constructor)
    return replace(prepared, query=query) if query is not None else prepared, witness


def assert_native_refusals(prepared, clients, send_refused):
    # 1290 sweep: exercise the documented web-only route on every device grant, with write and audit guards; backend/apps/makerspaces/origin_scope_routes_mobstaff.py:56-84 and origin_scope.py:138-146
    from tests.census.inventory_census_D07 import MISSING, answer

    absent = replace(prepared, bindings={**prepared.bindings, "organization_id": MISSING})
    for slug, client in clients.items():
        response = send_refused(client, prepared)
        missing = send_refused(client, absent)
        detail = ("Native member sessions cannot use delegated authority." if slug == "member"
                  else "Makerspace target could not be resolved.")
        assert answer(response) == answer(missing) == (403, "permission_denied"), (
            prepared.operation.key, slug, response.data, missing.data)
        assert response.data == missing.data and response.data["detail"] == detail


def assert_control(op, response, witness, actor, held):
    case = op.bare_name, op.method
    if case in staff.CASES:
        staff.assert_control(case, response, witness)
    elif case in operations.CASES:
        operations.assert_control(case, response, witness, held)
    elif case in people.CASES:
        people.assert_control(case, response, witness)
    elif case in series.CASES:
        series.assert_control(op, response, witness)
    elif case in shop.CASES:
        shop.assert_control(case, response, witness, actor)
