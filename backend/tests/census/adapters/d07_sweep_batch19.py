"""Wire batch 19 fixtures through the shared D07 validator and result checks."""
from tests.census.adapters import d07_sweep_batch19_admin as admin
from tests.census.adapters import d07_sweep_batch19_finance as finance
from tests.census.adapters import d07_sweep_batch19_procurement as procurement
from tests.census.adapters import d07_sweep_batch19_qr as qr
from tests.census.adapters.d07_sweep_batch15 import prepare_command


CASES = admin.CASES | finance.CASES | procurement.CASES | qr.CASES


def prepare_control(op, world, transport, store, settings):
    # 1290 sweep: validate complete wire fixtures and preserve their authoritative selectors; backend/apps/boxes/api_views_qr.py:73-77 and backend/apps/payments/views_pricing_items.py:69-79
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in admin.CASES:
            bindings, body, query, witness = admin.control(case, world, settings)
        elif case in finance.CASES:
            bindings, body, query, witness = finance.control(case, world, store)
        elif case in procurement.CASES:
            bindings, body, query, witness = procurement.control(case, world)
        else:
            bindings, body, query, witness = qr.control(case, world)
    return prepare_command(op, world, transport, bindings, body, query, route_defaults=False), witness


def filtered_rows(case, actions):
    if case in finance.CASES:
        # 1290 sweep: assert the exact empty money area for standing roles with no owned charge type; backend/apps/operations/dashboard_attention.py:190-197,226-251
        queue_actions = {"view_finance", "manage_makerspace", "manage_machines", "manage_events", "manage_bookings",
                         "manage_members", "issue_request", "return_request", "manage_shop"}
        if case == finance.ATTENTION and not queue_actions & actions:
            return {"areas": [], "waiting": [], "errors": []}
        return finance.filtered_rows(case, actions)
    return None


def assert_control(case, response, witness, actions):
    # 1290 sweep: keep each admitted role's seeded result proof in addition to the schema witness; backend/apps/makerspaces/public_page_editor_views.py:54-94 and backend/apps/payments/views_area_queue.py:103-122
    if case in admin.CASES:
        admin.assert_control(case, response, witness)
    elif case in finance.CASES:
        finance.assert_control(case, response, witness, actions)
    elif case in procurement.CASES:
        procurement.assert_control(case, response, witness, actions)
    elif case in qr.CASES:
        qr.assert_control(case, response, witness)
