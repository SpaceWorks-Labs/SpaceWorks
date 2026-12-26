"""D07-INV lane D shard, part 2 (CEN-CD): platform-actor state for the `backup` family and the self-host moves.

Loaded by `inv_lanes_D07` (import touches no database). Every row is made by the surface production uses where one exists
(`selfhost_move.request_move` / `decide`) and by the model otherwise (an archive row is what the backup builder leaves; the
builder itself needs a host supervisor). Each helper is cached in `world.objects`, so FACTS and BUILDERS (the factory runs FACTS
first) share one row per case. `PLATFORM_SETTINGS` / `PLATFORM_PATCHES` are read by the platform probe's environment fixture.
"""
import uuid

PLATFORM_FAMILIES = frozenset({"backup", "tenant_migration"})


def age_recipient(seed=9):
    """A syntactically valid native age recipient (32 bytes, bech32 `age1...`): the validators check shape, never the curve."""
    from apps.backup.recipients_bech32 import convert_bits, encode
    return encode("age", convert_bits(bytes([seed]) * 32, 8, 5, pad=True))


def platform_settings():
    """The server's own restore identity (one-space archives, drills, deployment identity) and the platform key (self-host move export)."""
    return {
        "TENANT_MIGRATION_AGE_RECIPIENT": age_recipient(9),
        "TENANT_MIGRATION_AGE_IDENTITY_FILE": "/private/d07-target-age-identity.txt",
        "BACKUP_AGE_RECIPIENT": age_recipient(7),
    }

# Worker hand-offs the home control would otherwise run inline (eager Celery): the probe asserts the REQUEST, not a restore.
PLATFORM_PATCHES = {  # target -> return value (None: the default mock). The census blocks real DNS, so the primary store answers "no object".
    "apps.backup.views_offsite.rehydrate_backup_archive_task.delay": None,
    "apps.backup.tasks_space_restore.dispatch_preview": None,
    "apps.backup.tasks_space_restore.dispatch_apply": None,
    "apps.backup.tasks.run_restore_drill_now_task.delay": None,
    "apps.backup.views_archives.run_backup_archive_task.delay": None,  # the build reads object storage
    "apps.tenant_migration.selfhost_move._dispatch": None,
    "apps.backup.storage.object_exists": False,
}


UNKNOWN_ID_DEFECTS = {}  # (none: the d07 cencd-4 XPASS showed the unknown restore id already answers a typed 404)


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _cached(world, key, make):
    found = world.objects.get(key)
    if found is None:
        found = world.objects[key] = make()
    return found


def archive(world, scope="deployment", *, status="available", tag="a"):
    """An AVAILABLE, unexpired archive row. A one-space archive is a `tenant_slice_v2` restore point of the home space."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.backup.models import BackupArchive

    def make():
        ident, now = uuid.uuid4(), timezone.now()
        space = scope == "makerspace"
        fields = dict(
            id=ident, scope=scope, status=status, object_key=f"backup-archives/{scope}/{ident}.tar.age", size_bytes=4096,
            archive_sha256=ident.hex * 2, age_encrypted=True, completed_at=now, expires_at=now + timedelta(days=30),
            format="tenant_slice_v2" if space else "", makerspace=world.space if space else None,
            manifest={"format": "tenant_slice_v2", "snapshot_at": now.isoformat(), "server_restorable": True}
            if space else {"format": "spaceworks-phase5a-v3"})
        with _admitted(world):
            return BackupArchive.objects.create(**fields)
    return _cached(world, f"d07-archive-{scope}-{status}-{tag}", make)


def destination_with_copy(world):
    """A destination that holds a BYTES_VERIFIED copy of a deployment archive whose primary object is absent (rehydration)."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.backup.models import BackupDestination, BackupDestinationUpload

    def make():
        row = archive(world, tag="rehydrate")
        dest = BackupDestination(name=f"d07-dest-{row.pk.hex[:8]}", endpoint_url="https://offsite.example.test", bucket="d07-offsite",
                                 region="us-east-1", prefix="d07", addressing_style="path", retention_days=90)
        dest.set_access_key_id("AKIAD07TEST")
        dest.set_secret_access_key("d07-secret")
        dest.save()
        BackupDestinationUpload.objects.create(
            destination=dest, archive=row, archive_id_snapshot=row.pk, scope_snapshot=row.scope,
            archive_completed_at_snapshot=row.completed_at, expected_size_bytes=row.size_bytes, expected_sha256=row.archive_sha256,
            integrity_source="archive_row", remote_locator=f"d07/{row.pk}", state="bytes_verified", next_attempt_at=timezone.now(),
            verified_at=timezone.now(), verified_size_bytes=row.size_bytes, verified_sha256=row.archive_sha256,
            expires_at=timezone.now() + timedelta(days=30))
        return dest
    return _cached(world, "d07-destination-copy", make)


def restore_operation(world, *, stage="requested"):
    from apps.backup.models import RestoreOperation

    def make():
        return RestoreOperation.objects.create(archive=archive(world, tag="restore"), kind="rollback_in_place", stage=stage,
                                               requested_by=world.actor, requested_by_username_snapshot=world.actor.username)
    return _cached(world, f"d07-restore-{stage}", make)


def quiesced_restore(world):
    """A restore awaiting its decision under quiescence: stage `quiesced`, recovery mode `quiesced`, an open deadline."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.backup.models import DeploymentRecoveryState, RestoreOperation

    def make():
        row = restore_operation(world, stage="quiesced")
        RestoreOperation.objects.filter(pk=row.pk).update(decision_deadline_at=timezone.now() + timedelta(hours=1))
        state = DeploymentRecoveryState.load()
        state.mode, state.active_restore = "quiesced", row
        state.save()
        return RestoreOperation.objects.get(pk=row.pk)
    return _cached(world, "d07-restore-quiesced-ready", make)


def space_restore(world):
    """One preview-ready restore of the home space (an unfinished one is unique per space)."""
    from django.utils import timezone
    from apps.backup.models import MakerspaceRestoreOperation

    def make():
        with _admitted(world):
            return MakerspaceRestoreOperation.objects.create(
                makerspace=world.space, archive=archive(world, "makerspace", tag="restore"), requested_by=world.actor,
                stage="preview_ready", preview={}, preview_ready_at=timezone.now(), snapshot_at=timezone.now())
    return _cached(world, "d07-space-restore", make)


def drill_report(world):
    from django.utils import timezone
    from apps.backup.models import RestoreDrillReport

    def make():
        row = archive(world, "makerspace", tag="drill")
        return RestoreDrillReport.objects.create(
            makerspace=world.space, makerspace_id_snapshot=world.space.pk, archive=row, archive_id_snapshot=row.pk,
            started_at=timezone.now(), finished_at=timezone.now(), outcome="passed", checks={"row_total": 1})
    return _cached(world, "d07-drill-report", make)


def selfhost_move(world, *, status="requested"):
    """A move request of the home space written by `request_move`, advanced by the real `decide` (and a file when exported)."""
    import tempfile
    from pathlib import Path
    from apps.tenant_migration import selfhost_move as moves
    from tests.organizations.test_org_authority import make_user
    from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest

    def make():
        with _admitted(world):
            move = moves.request_move(world.actor, world.space, "d07 platform probe")
            if status in {"approved", "exported"}:
                deciding = _cached(world, "d07-move-super", lambda: make_user(f"d07-move-super-s{world.space.pk}", is_superuser=True, role="superadmin"))
                move = moves.decide(deciding, move, approve=True, note="d07")
            if status == "exported":
                path = Path(tempfile.gettempdir(), f"d07-move-{move.pk}.tar.age")
                path.write_bytes(b"d07-age-encrypted")
                SelfHostMoveRequest.objects.filter(pk=move.pk).update(status="exported", artifact_path=str(path), artifact_sha256="c" * 64)
        return SelfHostMoveRequest.objects.get(pk=move.pk)
    return _cached(world, f"d07-selfhost-{status}", make)


BY_NAME = {
    "admin-backup-download-url": lambda w: {"archive_id": archive(w).pk},
    "admin-backup-archive-rehydrate": lambda w: {"archive_id": archive(w, tag="rehydrate").pk},
    "admin-restore-operation": lambda w: {"restore_id": restore_operation(w).pk},
    "admin-restore-decision": lambda w: {"restore_id": quiesced_restore(w).pk},
    "admin-space-restore": lambda w: {"restore_id": space_restore(w).pk},
    "admin-space-restore-abort": lambda w: {"restore_id": space_restore(w).pk},
    "admin-space-restore-confirm": lambda w: {"restore_id": space_restore(w).pk},
    "admin-platform-selfhost-move-approve": lambda w: {"pk": selfhost_move(w).pk},
    "admin-platform-selfhost-move-reject": lambda w: {"pk": selfhost_move(w).pk},
    "admin-platform-selfhost-move-export": lambda w: {"pk": selfhost_move(w, status="approved").pk},
    "admin-platform-selfhost-move-discard": lambda w: {"pk": selfhost_move(w, status="exported").pk},
    "admin-platform-selfhost-move-download-url": lambda w: {"pk": selfhost_move(w, status="exported").pk},
}
LISTS = {  # a list control's declared non-empty witness: the row of the home space the list reads
    ("admin-deployment-backups", "GET"): lambda w: archive(w),
    ("admin-makerspace-backups", "GET"): lambda w: archive(w, "makerspace"),
    ("admin-makerspace-restores", "GET"): space_restore,
    ("admin-restore-operations", "GET"): restore_operation,
    ("admin-platform-restore-drills", "GET"): drill_report,
    ("admin-platform-selfhost-moves", "GET"): selfhost_move,
}


def platform_state(operation, world):
    make = BY_NAME.get(operation.bare_name)
    found = make(world) if make else {}
    witness = LISTS.get((operation.bare_name, operation.method))
    if witness:
        witness(world)
    return found


def platform_facts(operation, world):
    """Body values the sampler cannot derive: the rehydration destination, restore archives, the typed slug, the target key."""
    name = operation.bare_name
    if name == "admin-backup-archive-rehydrate":
        return {"destination": destination_with_copy(world).pk}
    if name == "admin-restore-operations" and operation.method == "POST":
        return {"archive": archive(world).pk, "kind": "rollback_in_place"}
    if name == "admin-makerspace-restores" and operation.method == "POST":
        return {"archive": archive(world, "makerspace", tag="request").pk}
    if name == "admin-space-restore-confirm":
        return {"confirm_slug": world.space.slug}
    if name == "admin-platform-restore-drills" and operation.method == "POST":
        archive(world, "makerspace", tag="drill")
        return {"makerspace_id": world.space.pk}
    if name == "admin-platform-selfhost-move-export":
        return {"recipient": age_recipient(5)}
    return {}


BUILDERS = (platform_state,)
FACTS = (platform_facts,)
