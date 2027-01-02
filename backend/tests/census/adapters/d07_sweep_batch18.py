"""Prepare batch 18 controls through the common D07 validator and sender."""
from contextlib import contextmanager
from dataclasses import replace

from tests.census.adapters import d07_sweep_batch18_certificates as certificates
from tests.census.adapters import d07_sweep_batch18_events as events
from tests.census.adapters import d07_sweep_batch18_finance as finance
from tests.census.adapters import d07_sweep_batch18_loans as loans
from tests.census.adapters.d07_sweep_batch15 import prepare_command


CASES = certificates.CASES | events.CASES | finance.CASES | loans.CASES
COMMITTED_ROUTES = frozenset(name for name, _method in finance.COMMITTED)


def prepare_control(op, world, transport, store):
    # 1290 sweep: validate wire inputs against the mounted serializer and retain the explicitly seeded aggregate; backend/apps/events/submissions/views_projects.py:74-96 and backend/apps/hardware_requests/handover_views.py:41-80
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    case = op.bare_name, op.method
    query = None
    if case in finance.COMMITTED:
        from tests.census.adapters.d02_construction_keys import construction_keys

        with construction_keys(world.space):
            bindings, body, query, witness = finance.committed_control(case, world, store)
    else:
        with boundary_tenant_write(world.space.pk):
            if case in certificates.CASES:
                bindings, body, witness = certificates.control(case, world, store)
            elif case in events.CASES:
                bindings, body, witness = events.control(case, world, op)
            elif case in loans.CASES:
                bindings, body, witness = loans.control(case, world, store)
                query = loans.query_for(case, witness)
            else:
                bindings, body, query, witness = finance.report_control(case, world)
    return prepare_command(op, world, transport, bindings, body, query, route_defaults=False), witness


def for_actor(op, prepared, witness, world, actor, transport, client, refuse):
    if (op.bare_name, op.method) != events.COMMIT:
        return prepared, witness
    # 1290 sweep: confirm another actor's preview is concealed before issuing a preview owned by this admitted actor; backend/apps/events/mentoring/import_workflow.py:27-32
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.inventory_census_D07 import answer

    response = refuse(client, prepared)
    missing = refuse(client, replace(prepared, body={**prepared.body, "preview_token": "00000000-0000-4000-8000-000000000000"}))
    assert answer(response) == answer(missing) == (404, "not_found") and response.data == missing.data
    team, _preview = witness
    with boundary_tenant_write(world.space.pk):
        body, preview = events.import_commit(team, actor)
    local = replace(world, actor=actor, clients={**world.clients, transport: client})
    return prepare_command(op, local, transport, prepared.bindings, body, None, route_defaults=False), (team, preview)


@contextmanager
def restore_storage(case, store):
    # 1290 sweep: roll staged bytes back with issue/return and artwork promotion; backend/apps/evidence/storage.py:181-237 and backend/apps/events/certificate_artwork_storage.py:86-131
    if case not in loans.STORAGE | {certificates.FINALIZE}:
        yield
        return
    before = store.copy()
    try:
        yield
    finally:
        store.clear()
        store.update(before)


def assert_control(case, response, witness):
    if case in certificates.CASES:
        certificates.assert_control(case, response, witness)
    elif case in events.CASES:
        events.assert_control(case, response, witness)
    elif case in loans.CASES:
        loans.assert_control(case, response.data, witness)
    elif case in finance.CASES:
        finance.assert_control(case, response, witness)
