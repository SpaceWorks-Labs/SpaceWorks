"""D07-INV lane D committed-world platform probe: tenant-migration SOURCE cutover routes (CEN-CD, decision 1130).

`quiesce` and `archive-source` take the source gate's advisory locks on their own connection (`gate_locks`), so they can never run in a
rolled-back probe (the lock waits on the open test transaction: the 50-minute hang of cencd-2). Here, in lane B's COMMITTED world, the rows
are committed first and the platform control runs LAST (it archives the space). Per route, as `test_inv_platform_D07`: every tenant staff
role of the home space gets the identical typed 403; the platform actor naming an unknown id gets the typed 404; the platform control then
succeeds with the declared status. Pins: `inv_lane_d_05_D07.record` (kind `lane_d_committed_slots`, id `name@@METHOD@@path@@slot`).
"""
from uuid import UUID

import pytest

from tests.census import inv_lane_d_03_D07 as tm
from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_d_05_D07 import pinned_ids
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inv_probe_D07 import worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_inv_lane_b_02_D07 import committed_world  # noqa: F401  (fixture)

pytestmark = [pytest.mark.area_tenancy, pytest.mark.inv_tenant_migration]
ROUTES = {"tenant-migration-source-quiesce": ("job_id",), "tenant-migration-source-archive": ("pairing_id",),
          "tenant-migration-source-recover": ("pairing_id",), "tenant-migration-target-activate": ("job_id", "pairing_id")}


# CUTOVER-DEADLOCK lane (after 1169): quiesce/archive/recover used to self-deadlock on the request's own shared source-gate hold; the middleware
# now leaves those routes (SELF_LOCKING_HTTP_ROUTES) to take the exclusive lock themselves, so they run like every other case.


def ident(op, slot):
    return case_id(op, slot)


def cases():
    chosen = [(op, slot) for op in operations() if op.bare_name in ROUTES for slot in ROUTES[op.bare_name]]
    if not qualifying(lane="d") and not qualifying(lane="platform"):
        keep = pinned_ids()
        chosen = [(op, slot) for op, slot in chosen if ident(op, slot) in keep]
    return [pytest.param(op, slot, id=ident(op, slot)) for op, slot in chosen]


def state(op, home):
    """Committed rows and the body for the route (writers only: `approve_pairing`, the export writer, the quiesced gate the real export
    leaves, `cutover.retire_source`, and a peer receipt signed with the second deployment's generated key). Returns (bindings, body)."""
    from apps.tenant_migration import cutover
    from apps.tenant_migration.models_protocol import MigrationReceipt
    from tests.tenant_migration.protocol_helpers import signed_envelope
    name = op.bare_name
    if name == "tenant-migration-target-activate":
        pair, job = tm.target_pairing(home)
        source, private = home.objects["d07-tm-source-private"]
        receipt = signed_envelope(pair, MigrationReceipt.Operation.SOURCE_CUTOVER, source, private)
        return {"job_id": job.pk, "pairing_id": pair.pk}, {"receipt": receipt}
    export = tm.completed_export(home)  # the finished export, its pairing digest and the QUIESCED gate (last: a closed gate freezes writes)
    pair = tm.source_pairing(home)
    if name == "tenant-migration-source-recover":
        cutover.retire_source(pairing=pair, makerspace=home.space, actor=tm.superadmin(home))
        target, private = home.objects["d07-tm-target-private"]
        return {"pairing_id": pair.pk}, {"receipt": signed_envelope(pair, MigrationReceipt.Operation.TARGET_ABORT, target, private)}
    return {"job_id": export.pk} if name == "tenant-migration-source-quiesce" else {"pairing_id": pair.pk}, None


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,slot", cases())
def test_source_cutover_route_is_platform_only_and_names_its_object(op, slot, committed_world, monkeypatch):  # noqa: F811
    from tests.census.assertions_census_D07 import require_success, success_contract
    from tests.organizations.test_org_authority import make_user
    from tests.stage4.helpers import bearer_client

    home, _away = worlds(committed_world)
    platform = bearer_client(make_user("d07-cd-platform", is_superuser=True, role="superadmin"), recent=True)
    prepared = prepare(op, home, transport="browser")
    bindings, body = state(op, home)
    bindings = {**prepared.bindings, **bindings}  # keep the home makerspace_id binding
    if op.bare_name == "tenant-migration-target-activate":  # the target space's lifecycle seam, bound as tests/tenant_migration do
        from tests.tenant_migration.protocol_helpers import bind_job_state
        from apps.tenant_migration.models import TenantImportJob
        bind_job_state(monkeypatch, TenantImportJob.objects.get(pk=bindings["job_id"]))
    body = prepared.body if body is None else body
    for transport in ("browser", "native"):  # the home Space Manager, on both transports
        before = domain_audit_count()
        with no_domain_writes(route_name=op.bare_name):
            refused = send(committed_world.clients[transport], op, body=body, query=prepared.query, bindings=bindings)
        # recover's committed world is already MIGRATED_OUT/archived (retire_source ran first), and an archived space is concealed from its own
        # staff as a missing one (404), exactly as for any archived tenant; every other cutover route is still open and answers 403.
        # The browser session is concealed as 404; the native bearer of an archived space no longer authenticates (401).
        expected = ((404, "not_found") if transport == "browser" else (401, "not_authenticated")) if op.bare_name == "tenant-migration-source-recover" else (403, "permission_denied")
        assert answer(refused) == expected, (op.key, transport, answer(refused))
        assert domain_audit_count() == before
    with no_domain_writes(route_name=op.bare_name):
        missing = send(platform, op, body=body, query=prepared.query, bindings={**bindings, slot: UUID(int=MISSING)})
    assert answer(missing) == (404, "not_found"), (op.key, slot, answer(missing), missing.data)
    response = send(platform, op, body=body, query=prepared.query, bindings=bindings)
    require_success(op, response, success_contract(op))
