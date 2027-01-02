"""Platform-actor variant of the inventory probes for superadmin-only, deployment-level families (decision 1085(3)).

`backup` and `tenant_migration` routes carry no tenant: the tenant-scoped "foreign tenant / foreign object" probes cannot
apply. Their contract is platform authority, so each operation is proved three ways:

1. the HOME CONTROL runs as the platform superadmin on the browser and must succeed (declared status and result witness);
2. EVERY tenant staff role (the full catalogue, the Space Manager included) is refused with the IDENTICAL typed 403, and no
   domain write or audit row happens;
3. for an operation with an object path slot, the superadmin naming an UNKNOWN id gets the typed 404 (the object, not the
   authority, is missing), with no domain write.

Together they discharge obligation 1 (path slots) and obligation 6 (tenantless) for these families. A case is credited only
when pinned (key `platform_cases` of `inv_pins_platform_D07.json`, written by `record` at the foot of this file)
unless the run passes `--inv-qualify=platform` (or `all`, or a lane owning the app, decision 1105).
"""
import json
import re
import sys
from pathlib import Path
from uuid import UUID

import pytest

from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, pinned, qualifying
from tests.census.inventory_census_D07 import MISSING, PARAM, answer, operations, send
from tests.census.test_role_matrix_census_D07 import role_matrix_world  # noqa: F401  (module fixture: one actor per role)
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (the fixture role_matrix_world builds on)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_platform]
FAMILIES = frozenset({"backup", "tenant_migration"})
REFUSAL = (403, "permission_denied")


def eligible():
    """Superadmin-only operations of the families. `route_class` (the product SURFACE registry, which this harness must not
    change) files several of them as membership-only, so the class declaration (`IsActiveSuperAdmin` or an inline superadmin
    check, `superadmin_only`) decides as well as the PLATFORM_ONLY registry (decision 1088)."""
    from tests.census.inv_probe_D07 import platform_only
    from tests.census.test_role_matrix_census_D07 import superadmin_only
    from tests.census.inv_lane_d_04_D07 import EXTRA_PLATFORM_OPERATIONS  # CEN-CD: two superadmin-only operations of lane D's other apps
    return [op for op in operations() if (app_of(op) in FAMILIES or op.bare_name in EXTRA_PLATFORM_OPERATIONS)
            and (platform_only(op) or superadmin_only(op))]


def slots(op):
    return [name for _converter, name in PARAM.findall(op.path) if name not in {"makerspace_id", "makerspace_pk"}]


# CEN-CD (decision 1130): routes the ROLLED-BACK probe can never run. The source cutover pair takes advisory locks on its own connection and
# `recover` / `activate` need committed rows plus a signed peer receipt: they run in `test_inv_lane_d_05_D07` (lane B's committed world).
COMMITTED_ROUTES = frozenset({"tenant-migration-source-quiesce", "tenant-migration-source-archive", "tenant-migration-source-recover",
                              "tenant-migration-target-activate"})
BLOCKED = {
    "admin-platform-restore-drill-settings": "harness: no declared result witness for DrillSettingsSerializer.restore_drill_interval_days "
                                              "(success_schema_census_D07.declared_witness)",
    "tenant-migration-import-archive-chunk": "harness: shared `send` cannot carry the application/offset+octet-stream body and Upload-Offset header",
    "tenant-migration-import-archive-complete": "needs an uploading job holding the complete ciphertext (binary protocol, see archive-chunk)",
    "tenant-migration-import-decisions": "needs a staged real encrypted migration archive (rows_archive_path / decrypted_archive)",
}


PINS_FILE = Path(__file__).with_name("inv_pins_platform_D07.json")


def platform_pinned():
    """Own pin key `platform_cases` (one id per operation), NOT the shared `slots`/`tenantless` kinds: the shared manager-driven probes would
    re-run every platform pin as a tenant Space Manager and answer 403 (cencd-13: 70 reds). Written by `record` below, never by hand."""
    return frozenset(json.loads(PINS_FILE.read_text(encoding="utf-8")).get("platform_cases", ())) if PINS_FILE.exists() else frozenset()


def record(logs):
    """python -m tests.census.test_inv_platform_D07 <-vv log>...: an operation is pinned when its case PASSED in every log."""
    seen = {}
    line = re.compile(r"^tests/census/test_inv_platform_D07\.py::\w+\[(.*)\] (PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = line.match(raw)
            if match:
                seen.setdefault(match[1], []).append(match[2])
    current = set(platform_pinned())
    for ident, outcomes in seen.items():
        (current.add if all(o == "PASSED" for o in outcomes) else current.discard)(ident)
    PINS_FILE.write_text(json.dumps({"platform_cases": sorted(current)}, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({"platform_cases": len(current)})


def chosen():
    keep = platform_pinned()
    return [op for op in eligible() if op.bare_name not in COMMITTED_ROUTES
            and (case_id(op) in keep or qualifying(app=app_of(op)) or qualifying(lane="platform"))]


@pytest.fixture(autouse=True)
def platform_environment(settings):
    """CEN-CD: the deployment facts the home control reads (this server's restore key, the platform key) and the worker hand-offs the
    request would otherwise run inline. The probe asserts the REQUEST each control makes, never a restore or an export."""
    from contextlib import ExitStack
    from unittest import mock
    from tests.census import inv_lane_d_02_D07 as backup_shard, inv_lane_d_03_D07 as migration_shard
    for name, value in backup_shard.platform_settings().items():
        setattr(settings, name, value)
    with ExitStack() as stack:
        for target, returned in {**backup_shard.PLATFORM_PATCHES, **dict.fromkeys(migration_shard.PATCHES)}.items():
            stack.enter_context(mock.patch(target, **({} if returned is None else {"return_value": returned})))
        yield


@pytest.fixture(scope="module")
def platform_client(role_matrix_world, django_db_blocker):  # noqa: F811
    from tests.organizations.test_org_authority import make_user
    from tests.stage4.helpers import bearer_client
    with django_db_blocker.unblock():
        from apps.accounts.models import User
        actor = make_user("d07-platform-super", is_superuser=True, role=User.Role.SUPERADMIN)
        yield bearer_client(actor, recent=True)


def marks_of(op):
    """The family marker, plus a strict xfail for a recorded PRODUCT DEFECT (CEN-CD): nothing is pinned from such a case."""
    from tests.census.inv_lane_d_02_D07 import UNKNOWN_ID_DEFECTS
    marks = [getattr(pytest.mark, "inv_" + app_of(op))]
    if op.bare_name in BLOCKED:
        marks.append(pytest.mark.skip(reason="CONCRETE BLOCKER " + BLOCKED[op.bare_name]))
    if op.bare_name in UNKNOWN_ID_DEFECTS:
        marks.append(pytest.mark.xfail(strict=True, reason="PRODUCT DEFECT " + UNKNOWN_ID_DEFECTS[op.bare_name]))
    return marks


PII_WINDOW_ROUTES = frozenset({"admin-platform-selfhost-move-export", "tenant-migration-exports"})
QUIESCED_ROUTES = frozenset({"admin-restore-decision"})


def open_window(space):
    from apps.accounts import pii_access
    from apps.accounts.models import User

    pii_access.open_grant(User.objects.get(username="d07-platform-super"), space, "Exporting the space for its move")


def reopen_deployment():
    from apps.backup.models import DeploymentRecoveryState

    DeploymentRecoveryState.objects.filter(pk=1).update(mode=DeploymentRecoveryState.Mode.NORMAL)


@pytest.mark.parametrize("op", [pytest.param(op, id=case_id(op), marks=marks_of(op)) for op in chosen()])
def test_platform_family_route_is_superadmin_only_and_names_its_object(op, role_matrix_world, platform_client):  # noqa: F811
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.census.assertions_census_D07 import require_success, rollback_block, success_contract
    from django.db import transaction

    world = role_matrix_world
    manager = world.actors["space_manager"]
    local = from_objects(world.home, manager, world.base.rows[world.home.pk], world.base.clients)
    # Decision 2235: a move export needs the superadmin's open personal-data window. It opens before the list of people
    # is approved, as on the screen: opening it adds the opener to that list, and a changed list is refused.
    if op.bare_name in PII_WINDOW_ROUTES:
        open_window(world.home)
    prepared = prepare(op, local, transport="browser")
    with rollback_block():  # 1. the platform control succeeds
        response = send(platform_client, op, body=prepared.body, query=prepared.query, bindings=prepared.bindings)
        transaction.set_rollback(True)
    require_success(op, response, success_contract(op))
    before = domain_audit_count()
    for role in ROLE_CATALOG:  # 2. every tenant staff role gets the identical typed 403
        if op.bare_name in QUIESCED_ROUTES:  # the deployment is quiesced here: a tenant cannot even authenticate
            with no_domain_writes(route_name=op.bare_name):
                shut = send(world.clients[role.slug], op, body=prepared.body, query=prepared.query, bindings=prepared.bindings)
            # A member never passes the staff surface, which is judged before the quiesce check.
            expected = REFUSAL if role.slug == "member" else (401, "deployment_quiesced")
            assert answer(shut) == expected, (op.key, role.slug, answer(shut), shut.data)
        with rollback_block():
            if op.bare_name in QUIESCED_ROUTES:  # and the route itself still refuses them once they can sign in
                reopen_deployment()
            with no_domain_writes(route_name=op.bare_name):
                refused = send(world.clients[role.slug], op, body=prepared.body, query=prepared.query, bindings=prepared.bindings)
            assert answer(refused) == REFUSAL, (op.key, role.slug, answer(refused), refused.data)
            transaction.set_rollback(True)
        assert domain_audit_count() == before
    converters = {name: converter for converter, name in PARAM.findall(op.path)}
    for selector in slots(op):  # 3. an unknown id is the typed 404 for the platform actor
        with no_domain_writes(route_name=op.bare_name):
            missing = send(platform_client, op, body=prepared.body, query=prepared.query,
                           bindings={**prepared.bindings, selector: UUID(int=MISSING) if converters[selector] == "uuid" else MISSING})
        assert answer(missing) == (404, "not_found"), (op.key, selector, answer(missing), missing.data)
        assert domain_audit_count() == before


if __name__ == "__main__":
    record(sys.argv[1:])
