"""D07-INV lane D shard, part 3 (CEN-CD): platform-actor state for the `tenant_migration` family.

Loaded by `inv_lanes_D07` (import touches no database). Disclosure approvals, export jobs, pairings and import jobs are made by
the writers production uses (`admission.approve_closure`, `create_migration_export_job`, `pairing.approve_pairing`, and
`tests.tenant_migration.protocol_helpers` for the second deployment's identity and the target import row). The signing key of the
peer deployment is generated in the test (`receipt_crypto.generate_key_material`). Everything is cached in `world.objects`.
"""
from datetime import timedelta
import uuid

from tests.census.inv_lane_d_02_D07 import _admitted, _cached, age_recipient

PATCHES = (
    "apps.tenant_migration.tasks.run_migration_export_job_task.delay",
    "apps.tenant_migration.tasks.run_import_job_task.delay",
    "apps.tenant_migration.tasks.stage_import_job_task.delay",
)


def superadmin(world):
    from tests.organizations.test_org_authority import make_user
    return _cached(world, "d07-tm-super", lambda: make_user(f"d07-tm-super-s{world.space.pk}", is_superuser=True, role="superadmin"))  # per space: home and away both build


def approval(world):
    """A live approval of the home space's CURRENT closure, every identity approved (the writer the console uses)."""
    from apps.tenant_migration import admission

    def make():
        closure = admission.compute_pending_closure(world.space)
        with _admitted(world):
            return admission.approve_closure(
                actor=superadmin(world), makerspace=world.space, digest=closure["digest"],
                decisions=[{"user_id": item["id"], "approved": True} for item in closure["identities"]])
    return _cached(world, "d07-tm-approval", make)


def export_job(world, *, available=False):
    """A PORTABLE migration export job of the home space through `create_migration_export_job`; AVAILABLE when a link is issued."""
    from django.utils import timezone
    from apps.data_export.models import DataExportJob
    from apps.tenant_migration.services_export_job import create_migration_export_job

    def make():
        with _admitted(world):
            job = create_migration_export_job(actor=superadmin(world), makerspace=world.space, approval=approval(world),
                                              target_age_recipient=age_recipient(3))
            if available:
                DataExportJob.objects.filter(pk=job.pk).update(status="available", expires_at=timezone.now() + timedelta(days=1))
        return DataExportJob.objects.get(pk=job.pk)
    return _cached(world, f"d07-tm-export-{available}", make)


def source_pairing(world):
    """A pairing whose SOURCE is this deployment and whose target is a second one (`approve_pairing`, peer key generated here)."""
    from tests.tenant_migration.protocol_helpers import source_pairing as make_pairing

    def make():
        pair, target, target_private = make_pairing(superadmin(world), world.space)
        world.objects["d07-tm-target-private"] = (target, target_private)
        return pair
    return _cached(world, "d07-tm-source-pairing", make)


def target_pairing(world):
    """A pairing whose TARGET is this deployment, with its import job (target space IMPORTING) and the source's signing key."""
    from tests.tenant_migration.protocol_helpers import import_job, target_pairing as make_pairing

    def make():
        pair, source, source_private = make_pairing(superadmin(world))
        world.objects["d07-tm-source-private"] = (source, source_private)
        return pair, import_job(pair)
    return _cached(world, "d07-tm-target-pairing", make)


def import_row(world, *, status):
    from django.utils import timezone
    from apps.tenant_migration.models import TenantImportJob

    def make():
        report = {"format_version": 1, "target_makerspace_id": world.space.pk, "imported": {"x.Y": 1}, "resolved": {}, "dropped": {},
                  "identities_linked": 0, "identities_created": 0, "external_references_created": 0}
        return TenantImportJob.objects.create(
            source_archive_digest="a" * 64, status=status, actor=superadmin(world), verification_report=report if status == "completed" else {},
            expires_at=timezone.now() + timedelta(days=1))
    return _cached(world, f"d07-tm-import-{status}", make)


def completed_export(world):
    """A finished PORTABLE export whose archive digest is the source pairing's, and the QUIESCED source gate its manifest names
    (`source_gate` leases are fenced: owner and token travel in the export manifest, as the real export writes them)."""
    from django.utils import timezone
    from apps.data_export.models import DataExportJob
    from apps.tenant_migration.models import SourceMigrationGate, TenantMigrationExportJob

    def make():
        pair, job = source_pairing(world), export_job(world, available=True)
        now, owner = timezone.now(), uuid.uuid4()
        with _admitted(world):  # the export rows first: a closed gate freezes the space's writes
            DataExportJob.objects.filter(pk=job.pk).update(manifest={"source": {"gate": {"owner_id": str(owner), "fencing_token": 1}}})
            TenantMigrationExportJob.objects.filter(pk=job.pk).update(archive_digest=pair.archive_digest)
            SourceMigrationGate.objects.create(
                makerspace=world.space, state=SourceMigrationGate.State.QUIESCED, owner_id=owner, fencing_token=1,
                actor=superadmin(world), heartbeat_at=now, lease_expires_at=now + timedelta(hours=1), presign_drain_until=now,
                quiesced_at=now)
        return job
    return _cached(world, "d07-tm-completed-export", make)


def tenant_migration_state(operation, world):
    name, method = operation.bare_name, operation.method
    if name == "tenant-migration-disclosure-revoke":
        return {"approval_id": approval(world).pk}
    if name == "tenant-migration-disclosure-approvals" and method == "GET":
        approval(world)
    elif name in {"tenant-migration-export-detail"}:
        return {"job_id": export_job(world).pk}
    elif name == "tenant-migration-source-quiesce":  # committed probe only (test_inv_lane_d_05): the finished export + its quiesced gate
        return {"job_id": completed_export(world).pk}
    elif name == "tenant-migration-export-download-url":
        return {"job_id": export_job(world, available=True).pk}
    elif name == "tenant-migration-exports" and method == "GET":
        export_job(world)
    elif name == "tenant-migration-pairings" and method == "GET":
        source_pairing(world)
    elif name == "tenant-migration-imports" and method == "GET":
        import_row(world, status="ready")
    elif name == "tenant-migration-import-detail":
        return {"job_id": import_row(world, status="ready").pk}
    elif name == "tenant-migration-import-run":
        return {"job_id": import_row(world, status="ready").pk}
    elif name == "tenant-migration-import-verification":
        return {"job_id": import_row(world, status="completed").pk}
    elif name == "tenant-migration-target-abort":
        pair, job = target_pairing(world)
        return {"job_id": job.pk, "pairing_id": pair.pk}
    return {}


def tenant_migration_facts(operation, world):
    name = operation.bare_name
    if name == "tenant-migration-disclosure-approvals" and operation.method == "POST":
        from apps.accounts import pii_access
        from apps.accounts.models import User
        from apps.tenant_migration import admission
        root = User.objects.filter(username="d07-platform-super").first()
        if root is not None:  # approving needs the window, and opening it adds the opener to the list
            pii_access.open_grant(root, world.space, "Exporting the space for its move")
        closure = admission.compute_pending_closure(world.space)
        return {"digest": closure["digest"], "decisions": [{"user_id": item["id"], "approved": True} for item in closure["identities"]]}
    if name == "tenant-migration-exports" and operation.method == "POST":
        return {"approval_id": str(approval(world).pk), "target_age_recipient": age_recipient(4)}
    if name == "tenant-migration-pairings" and operation.method == "POST":
        from apps.tenant_migration.deployment_keys import public_deployment_identity
        from tests.tenant_migration.protocol_helpers import external_identity
        peer, _private = external_identity("d07-peer-deployment")
        return {"migration_id": str(uuid.uuid4()), "source_tenant_id": str(world.space.pk), "archive_digest": "b" * 64,
                "source": public_deployment_identity(), "target": peer}
    return {}


BUILDERS = (tenant_migration_state,)
FACTS = (tenant_migration_facts,)
