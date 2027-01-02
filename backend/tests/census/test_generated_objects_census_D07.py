"""The shared factory drives additional registry owners and real nested selectors."""
from contextlib import ExitStack, contextmanager
from uuid import UUID

import pytest
from django.apps import apps

from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.adapters.d07_models import local_row, selector_models
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inventory_census_D07 import MISSING, PARAM, answer, operations, send, staff
from tests.census.test_objects_census_D07 import OBJECT_HTTP_CASES, object_world
from tests.census.adapters import d07_generated_state as generated_state
from tests.census.defects_census_D07 import consumable_refusals, object_marks, operator_refusals
from tests.census.test_role_matrix_census_D07 import matrix_external_doubles, role_matrix_world  # noqa: F401  (storage/provider doubles and the role roster)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


# The URL's makerspace_id binds the tenant and the view does a scoped lookup inside it, so the owner registry no longer
# lists these routes; the pk slot is still a real foreign-object probe (a report of another space vs a missing pk).
EXPLICIT_SLOTS = {"problem-report-triage": "hardware_requests.PublicProblemReport"}
JUDGE_WITHDRAWALS = {"events-programme-admin-judge-assignments-recuse", "events-programme-admin-judge-assignments-skip"}


def generated_cases():
    """Only explicit registry or ORM lookup evidence binds a selector to a model."""
    for op in operations():
        # Non-DRF method refusals use the protocol census; they have no DRF
        # handler to inspect. Unbound object/role dimensions still fail guards.
        if not staff(op) or getattr(op.callback, "cls", None) is None or op.bare_name not in MODEL_LOOKUPS:
            continue
        primary = "pk" if any(name == "pk" for _conv, name in PARAM.findall(op.path)) else "product_pk"
        handler = getattr(op.cls, getattr(op.callback, "actions", {}).get(op.method.lower(), op.method.lower()))
        for converter, selector in PARAM.findall(op.path):
            if selector == primary:
                if op.key not in OBJECT_HTTP_CASES:
                    yield op, converter, selector, apps.get_model(MODEL_LOOKUPS[op.bare_name][0]), True
            elif selector not in {"makerspace_id", "makerspace_pk", "makerspace_slug", "space_slug"}:
                models = selector_models(handler, selector, op.cls)
                if len(models) == 1 and converter in {"int", "uuid"}:
                    yield op, converter, selector, next(iter(models)), False
    for op in operations():
        if staff(op) and getattr(op.callback, "cls", None) is not None and op.bare_name in EXPLICIT_SLOTS:
            yield op, "int", "pk", apps.get_model(EXPLICIT_SLOTS[op.bare_name]), False


from tests.census.inv_pins_D07 import slot_pairs  # D07 inventory programme: pinned (proven) slot probes
from tests.census.inv_lanes_D07 import merged_set  # D07 inventory lanes: every shard exporting SLOT_PAIRS is credited alike
GENERATED_PATH_CASES = ({(op.key, selector) for op, _conv, selector, _model, _primary in generated_cases()} | slot_pairs()
                        | merged_set("SLOT_PAIRS"))


def committed_route(op):
    from tests.census.test_role_matrix_census_D07 import needs_committed_matrix
    return needs_committed_matrix(op)


@pytest.mark.parametrize("op,converter,selector,model,primary", [
    pytest.param(*case, id=case[0].method + ":" + case[0].path + ":" + case[2],
                 marks=object_marks(case[0], case[2])) for case in generated_cases()
    # Routes whose subject is written at an outermost transaction boundary run in test_generated_objects_committed_D07.
    if not committed_route(case[0])])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_generated_object_selector_has_real_foreign_and_missing_probes(
        op, converter, selector, model, primary, transport, object_world, role_matrix_world, settings, request):
    from django.db import transaction
    from tests.census import test_role_matrix_census_D07 as matrix_module
    from tests.census.adapters import d07_generated_sweep as sweep
    from tests.census.assertions_census_D07 import home_control, rollback_block
    from tests.census.oracles_census_D07 import early_answer

    def world_of(tenant):
        return from_objects(tenant, object_world.rows[tenant.pk]["makerspaces.MakerspaceMembership"].user,
                            object_world.rows[tenant.pk], object_world.clients)
    # The module world lives for the whole run: every control actor's recent-reauth window is re-stamped before a case, as
    # the role matrix does (the window check itself stays live).
    matrix_module.refresh_reauth(role_matrix_world)
    worlds = [world_of(tenant) for tenant in (object_world.home, object_world.away)]
    missing = UUID(int=MISSING) if converter == "uuid" else MISSING
    assert model._base_manager.filter(pk=missing).exists() is False
    from tests.census.test_objects_census_D07 import platform_only
    gated = not platform_only(op) and early_answer(op) is None
    # Both identities exist before the write detector. A route whose aggregate the generic factory cannot build (a state
    # the role matrix's reviewed subject makes) gets its row from that subject instead of a fabricated one.
    foreign = _attempt(model, worlds[1])
    if foreign is None:
        foreign = _reviewed_foreign(op, selector, model, worlds[1], transport, role_matrix_world, settings)
    restore_home = _restore_world(worlds[0])  # Preserve the away world's seeds across home rollbacks.
    savepoint = transaction.savepoint()
    failure, local, prepared = None, None, None
    try:
        local = local_row(model, worlds[0])
        assert local.pk != foreign.pk
        explicit = {"pk": local.pk} if op.bare_name in EXPLICIT_SLOTS else {}
        state = generated_state.seed(op, worlds[0])
        prepared = prepare(op, worlds[0], transport=transport, bindings={**explicit, **state.bindings} or None,
                           values=state.values or None)
        if state.finish:
            state.finish(prepared)
        if gated and generated_state.session_refused(op, transport):
            _session_refused_home(op, object_world.clients[transport], prepared)
        elif gated:
            # Review R1 finding 3: the identical local request is admitted first (rolled back).
            home_control(object_world.clients[transport], op, transport, body=prepared.body,
                         bindings=prepared.bindings)
    except Exception as generic:
        # The generic aggregate cannot reach the state this route needs. Its seeds (the local row included) are discarded with
        # the savepoint, and the role matrix's reviewed subject for the same route (if it has one) is tried instead.
        transaction.savepoint_rollback(savepoint)
        restore_home()
        if not gated:
            raise
        failure = generic
    else:
        transaction.savepoint_commit(savepoint)
        probes = (op, selector, primary, transport, foreign, missing, worlds)
        _probe_foreign_and_missing(*probes, object_world.clients[transport], prepared, None)
        return
    probes = (op, selector, primary, transport, foreign, missing, worlds)
    try:
        with rollback_block():
            with _reviewed_subject(op, worlds[0], transport, role_matrix_world, settings) as (prepared, storage):
                client = sweep.control_client(op, role_matrix_world, transport)
                assert str(prepared.bindings.get(selector)) != str(foreign.pk), (op.key, selector)
                _admit_home(op, client, prepared, storage)
                _probe_foreign_and_missing(*probes, client, prepared, getattr(prepared, "query", None))
            transaction.set_rollback(True)
    except Exception as exc:
        raise exc from failure
    finally:
        restore_home()


def _session_refused_home(op, client, prepared):
    """A native grant is refused this read outright (decision 226g): exactly that refusal, and nothing written."""
    with no_domain_writes(route_name=op.bare_name):
        response = send(client, op, body=prepared.body, bindings=prepared.bindings)
    assert answer(response) == (403, "full_session_required"), (op.key, response.data)


def _restore_world(world):
    """Capture the row cache and seed bookkeeping that must follow the database savepoint."""
    from tests.census.adapters.d02_workflow_worlds import _SEEDED
    from tests.census.adapters.d07_workflow_rows import _MARKER_TEST

    objects, seeds, owners = dict(world.objects), set(_SEEDED), dict(_MARKER_TEST)

    def restore():
        world.objects.clear()
        world.objects.update(objects)
        _SEEDED.clear()
        _SEEDED.update(seeds)
        _MARKER_TEST.clear()
        _MARKER_TEST.update(owners)

    return restore


def _attempt(model, world):
    """The generic fixture row, or None when the factory rejects it (the failed insert is rolled back)."""
    from django.db import transaction
    restore = _restore_world(world)
    savepoint = transaction.savepoint()
    try:
        row = local_row(model, world)
    except Exception:
        transaction.savepoint_rollback(savepoint)
        restore()
        return None
    transaction.savepoint_commit(savepoint)
    return row


@contextmanager
def _reviewed_subject(op, world, transport, role_world, settings):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters import d07_generated_sweep as sweep
    from tests.census.adapters.d07_sweep_batch02_rows import BADGE_PRINT_ROUTES

    if op.bare_name in JUDGE_WITHDRAWALS:
        from tests.census.adapters.d02_workflow_worlds import envelope
        from tests.census.adapters.d07_sweep_batch15 import prepare_command
        from tests.census.adapters.d07_sweep_batch16_judging import LIST, scoring_control
        from tests.census.adapters.d07_sweep_batch17_judging import project_world

        # Recuse and skip require the assigned judge and an open round over a frozen submission.
        with boundary_tenant_write(world.space.pk):
            project = project_world(world)
            event, snapshot = project.objects["event"], project.objects["snapshot"]
            _, _, _, assignment = scoring_control(LIST, world, world.actor, event, snapshot)
        world.objects["d07_withdrawal_assignment"] = assignment
        bindings = {"pk": event.pk, "assignment_id": assignment.pk}
        body = envelope(assignment.version, reason="D07 reviewed judge withdrawal")
        yield prepare_command(op, world, transport, bindings, body, None, route_defaults=False), None
        return

    with ExitStack() as stack:
        subject = sweep.sweep_world(op, world, transport, role_world, settings)
        if op.bare_name in BADGE_PRINT_ROUTES:
            # Release source-gate locks before the HTTP control while keeping the rendered PDF in the storage double.
            with boundary_tenant_write(world.space.pk):
                prepared = stack.enter_context(subject)
        else:
            prepared = stack.enter_context(subject)
        yield prepared


def _reviewed_foreign(op, selector, model, away, transport, role_world, settings):
    """A row of the AWAY space for a route the generic factory cannot build: the role matrix's own subject for `op`, seeded
    in the away world; its selector value is the foreign id (the row stays, so the probe finds it in another tenant)."""
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters import d07_generated_sweep as sweep
    from tests.census import test_role_matrix_census_D07 as matrix
    # The module holds the HOME space's tenant key (`role_matrix_world`); an encrypted subject of the away space needs its own.
    with ExitStack() as stack:
        with boundary_tenant_write(away.space.pk):
            stack.enter_context(matrix.tenant_keys(away.space))
        with sweep.away_identities(), _reviewed_subject(op, away, transport, role_world, settings) as (prepared, _storage):
            pk = prepared.bindings[selector]
    return model._base_manager.get(pk=pk)


def _admit_home(op, client, prepared, storage):
    """The matrix's admitted control: the home request succeeds (declared result) and is rolled back, staged bytes kept."""
    from django.db import transaction
    from tests.census.adapters import d07_generated_sweep as sweep
    from tests.census.assertions_census_D07 import require_success, rollback_block, success_contract

    contract = success_contract(op)
    with sweep.restored_storage(op, storage), rollback_block():
        response = send(client, op, body=prepared.body, bindings=prepared.bindings,
                        query=getattr(prepared, "query", None))
        transaction.set_rollback(True)
    require_success(op, response, contract)


def _probe_foreign_and_missing(op, selector, primary, transport, foreign, missing, worlds, client, prepared, query):
    from tests.census.assertions_census_D07 import identical_native_refusals
    from tests.census.oracles_census_D07 import foreign_answer

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for world in worlds for row in world.objects.values() if hasattr(row, "_meta")], domain_audit_count())
    before, responses = retained(), []
    for target in (foreign.pk, missing):
        with no_domain_writes(route_name=op.bare_name):
            response = send(client, op, body=prepared.body,
                            bindings={**prepared.bindings, selector: target}, query=query)
        assert retained() == before
        responses.append(response)
    from tests.census.guard_census_D07 import RECEIPT_FIRST_ROUTES
    if op.bare_name in RECEIPT_FIRST_ROUTES:
        # Decision 1503: the command receipt is written first and rolled back with the 404. Nothing is durable, and a
        # foreign target answers byte for byte like a missing one.
        from apps.events.models_commands import EventCommandReceipt
        assert not EventCommandReceipt.objects.filter(operation_uuid=prepared.body["operation_id"]).exists()
        assert responses[0].status_code == responses[1].status_code == 404
        assert responses[0].data == responses[1].data
        assert responses[0].content == responses[1].content
    # A foreign CHILD beneath the native grant's valid local parent reaches the
    # scoped get_object_or_404, rather than the outer native target-pin refusal.
    expected = foreign_answer(op, transport) if primary else (404, "not_found")
    if not primary and generated_state.session_refused(op, transport):
        expected = (403, "full_session_required")  # refused before any child lookup
    with operator_refusals(op, selector, responses), consumable_refusals(op, selector, responses):
        for response in responses:
            assert answer(response) == expected, (op.key, selector, transport, response.data)
        with identical_native_refusals(responses, transport):
            assert responses[0].data == responses[1].data
            assert responses[0].content == responses[1].content
