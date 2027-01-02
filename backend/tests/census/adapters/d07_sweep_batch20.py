"""Wire batch 20 fixtures to the shared matrix and result checks."""
from contextlib import contextmanager

from tests.census.adapters import d07_sweep_batch20_integrations as integrations
from tests.census.adapters import d07_sweep_batch20_rows as rows
from tests.census.adapters import d07_sweep_batch20_social as social


CASES = rows.CASES | integrations.CASES
IO_CASES = rows.ASSETS | integrations.CASES


@contextmanager
def io(case):
    # 1290 sweep: reuse the private SDK double for page uploads, reads and retained assets; backend/apps/makerspaces/website_assets.py:94-99 and website_serving.py:30-49
    from tests.census.adapters.d07_sweep_batch04_bookings import website_storage

    factory = website_storage() if case in rows.ASSETS else integrations.io(case)
    with factory as store:
        yield store


def prepare_control(op, world, transport, settings):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch15 import prepare_command

    # 1290 sweep: bind the reviewed local wire input without rebuilding a placeholder row; backend/apps/operations/views_stocktake.py:90-116 and backend/apps/integrations/views.py:97-104
    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in integrations.CASES:
            bindings, body, query, witness = integrations.control(case, world, settings)
        else:
            bindings, body, query, witness = rows.control(case, world)
    return prepare_command(op, world, transport, bindings, body, query, route_defaults=False), witness


def authority(case, clauses):
    # 1290 sweep: require the extra Space Manager action on the deliberately above-threshold count; backend/apps/operations/views_stocktake.py:131-161
    if case in {rows.APPROVE, rows.APPLY}:
        return clauses | {("all", frozenset({"manage_makerspace"}))}
    return clauses


def assert_control(case, response, witness, store):
    # 1290 sweep: retain the schema witness and assert the specific local result; backend/apps/operations/views_stocktake.py:94-148 and backend/apps/integrations/notification_slack_views.py:211-218
    if case in rows.CASES:
        rows.assert_control(case, response, witness, store)
    elif case in integrations.CASES:
        integrations.assert_control(case, response, witness)


def assert_native_attendance(op, clients, refuse):
    from types import SimpleNamespace
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.census.inventory_census_D07 import answer

    # 1290 sweep: preserve the earlier native member refusal and the web-only organizer authority contract; backend/apps/accounts/surface_policy.py:250-254 and backend/apps/makerspaces/origin_scope_routes_mobstaff.py:70-73
    prepared = SimpleNamespace(operation=op, bindings={}, body=None)
    for role in ROLE_CATALOG:
        response = refuse(clients[role.slug], prepared)
        detail = ("Native member sessions cannot use delegated authority." if role.slug == "member"
                  else "Makerspace target could not be resolved.")
        assert (*answer(response), str(response.data["detail"])) == (403, "permission_denied", detail), role.slug
