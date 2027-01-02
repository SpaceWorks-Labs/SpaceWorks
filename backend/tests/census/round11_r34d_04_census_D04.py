"""Round 34 lane D shard 04 (decisions 627, 760, 1016): backup archive registration, restore preflight, control-record rehydration, drills and retained-object capture (persisted worlds), real function bodies.

* ``archive_import.import_disaster_archive``  the registered archive is completed at the call instant and expires ``retention_days`` ELAPSED days after it (``timedelta(days=N)`` from its own ``completed_at``); storage is a named stand-in
* ``backup_control_preflight.run_restore_preflight``  the selected archive must carry retention metadata. A previously claimed recovery verifies the manifest even after that deadline passes.
* ``restore_control_records.rehydrate_control_record``  the host record preserves the archive's original completion, expiry, and decision deadline across database replacement.
* ``restore_drill.run_drill``  a failed drill's report stamps ``started_at`` and ``finished_at`` with the call instant (``age-keygen`` and the object download are named stand-ins; the digest check fails for real)
* ``object_reference_legacy.collect_retained`` / ``object_reference_capture.build_object_ownership_plan``  a ready event asset whose ``expires_at <= capture instant`` refuses capture (retention finalisation required), one microsecond earlier it is captured with its size and hash
"""
import hashlib
import json
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

from tests.census.ad_common_census_D04 import freeze
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.scenarios_census_D04 import EDGE, key

RETENTION_DAYS = 7


def _retention():
    from apps.backup.models import PlatformBackupSettings
    row = PlatformBackupSettings.load()
    row.retention_days = RETENTION_DAYS
    row.save(update_fields=("retention_days", "updated_at"))


def import_archive(case, patch):
    from apps.accounts.models import User
    from apps.backup import storage
    from apps.backup.archive_import import import_disaster_archive
    from apps.backup.models import BackupArchive
    at = case.now
    freeze(patch, at)
    _retention()
    patch.setattr(storage, "upload_archive", Mock())
    patch.setattr(storage, "delete_archive", Mock())
    actor = User.objects.create_superuser(username="r34d-import-" + case.name, password="secret")
    payload = b"encrypted archive"
    archive_id = uuid.uuid4()
    manifest = {"format": "spaceworks-phase5a-v2", "archive_id": str(archive_id), "scope": BackupArchive.Scope.DEPLOYMENT, "age_encrypted": True}
    with tempfile.TemporaryDirectory() as folder:
        encrypted = Path(folder, "archive.tar.age")
        encrypted.write_bytes(payload)
        import_disaster_archive(actor, encrypted, manifest, expected_sha256=hashlib.sha256(payload).hexdigest())
    archive = BackupArchive.objects.get(pk=archive_id)
    assert archive.completed_at == at and archive.expires_at == at + timedelta(days=RETENTION_DAYS), (case.name, archive.expires_at)


def preflight(case, patch):
    from django.core.management.base import CommandError
    from apps.accounts.models import User
    from apps.backup.backup_control_preflight import run_restore_preflight
    from apps.backup.models import BackupArchive, RestoreOperation
    at = case.now
    freeze(patch, at)
    actor = User.objects.create_superuser(username="r34d-preflight-" + case.name, password="secret")
    arguments = dict(current_oci_digest="", bundle_path=None, encrypted_file=None, decrypted_bundle=None, continuity_secrets=None,
                     build_info=dict, check_setting_policies=lambda settings: None)
    # An archive's expiry is immutable, so every probe has an independent archive and claimed restore.
    for expires_at in (at + EDGE, at, at - EDGE, None):
        status = BackupArchive.Status.RUNNING if expires_at is None else BackupArchive.Status.AVAILABLE
        archive = BackupArchive.objects.create(scope=BackupArchive.Scope.DEPLOYMENT, status=status, age_encrypted=True,
                                               object_key=f"backup-archives/deployment/{uuid.uuid4()}.tar.age",
                                               completed_at=at - timedelta(days=1) if expires_at else None,
                                               expires_at=expires_at)
        restore = RestoreOperation.objects.create(archive=archive, kind=RestoreOperation.Kind.DISASTER, requested_by=actor,
                                                  requested_by_username_snapshot=actor.username, fencing_token=uuid.uuid4(),
                                                  stage=RestoreOperation.Stage.CLAIMED)
        try:
            run_restore_preflight(restore.pk, "/nonexistent/r34d/manifest.json", **arguments)
        except CommandError as refusal:
            expected = ("The selected archive is not a completed age-encrypted deployment backup."
                        if expires_at is None else
                        "Import preflight refused [component_policy]: the extracted manifest file is unreadable.")
            assert str(refusal) == expected, (case.name, expires_at)
            restore.refresh_from_db()
            assert (restore.stage, restore.decision) == (RestoreOperation.Stage.CLAIMED,
                                                         RestoreOperation.Decision.PENDING)
            continue
        raise AssertionError((case.name, expires_at, "expected a refusal"))


def rehydrate(case, patch):
    from apps.backup.models import BackupArchive, RestoreOperation
    from apps.backup.outer_manifest import manifest_digest
    from apps.backup.restore_control_records import rehydrate_control_record
    at = case.now
    freeze(patch, at)
    archive_id, restore_id = uuid.uuid4(), uuid.uuid4()
    manifest_data = {"archive_id": str(archive_id)}
    completed, expires, deadline = at - timedelta(days=7), at - EDGE, at - timedelta(hours=1)
    archive_facts = {"id": str(archive_id), "object_key": f"backup-archives/deployment/{archive_id}.tar.age",
                     "sha256": "a" * 64, "size_bytes": 256, "manifest_sha256": manifest_digest(manifest_data),
                     "completed_at": completed.isoformat(), "expires_at": expires.isoformat()}
    record = {"restore_id": str(restore_id), "kind": RestoreOperation.Kind.DISASTER, "decision": "reset",
              "decision_deadline_at": deadline.isoformat(), "archive": archive_facts}
    with tempfile.TemporaryDirectory() as folder:
        control, manifest = Path(folder, "control.json"), Path(folder, "manifest.json")
        control.write_text(json.dumps(record), encoding="utf-8")
        manifest.write_text(json.dumps(manifest_data), encoding="utf-8")
        rehydrate_control_record(restore_id, {"archive_id": str(archive_id), "kind": RestoreOperation.Kind.DISASTER,
                                              "control_record": str(control), "manifest": str(manifest)})
    archive = BackupArchive.objects.get(pk=archive_id)
    assert archive.status == BackupArchive.Status.AVAILABLE
    assert (archive.completed_at, archive.expires_at, archive.archive_sha256) == (completed, expires, "a" * 64)
    restore = RestoreOperation.objects.get(pk=restore_id)
    assert (restore.stage, restore.decision, restore.decision_deadline_at) == (
        RestoreOperation.Stage.DB_RESTORING, RestoreOperation.Decision.RESET, deadline)


def archive_fields(case, patch):
    from django.core.management.base import CommandError
    import pytest

    from apps.backup.outer_manifest import manifest_digest
    from apps.backup.restore_control_records import _archive_fields

    completed = case.now
    archive_id = str(uuid.uuid4())
    manifest = {"archive_id": archive_id}
    facts = {"id": archive_id, "object_key": f"backup-archives/deployment/{archive_id}.tar.age",
             "sha256": "a" * 64, "size_bytes": 256, "manifest_sha256": manifest_digest(manifest),
             "completed_at": completed.isoformat(), "expires_at": (completed + EDGE).isoformat()}
    result = _archive_fields(facts, manifest, archive_id)
    assert (result["completed_at"], result["expires_at"]) == (completed, completed + EDGE)
    for cutoff in (completed, completed - EDGE, (completed + EDGE).replace(tzinfo=None)):
        with pytest.raises(CommandError) as refused:
            _archive_fields({**facts, "expires_at": cutoff.isoformat()}, manifest, archive_id)
        assert str(refused.value) == "The selected archive does not match the restore control record."


def drill(case, patch):
    from pathlib import PurePath
    from apps.backup import restore_drill
    from apps.backup.models import BackupArchive, RestoreDrillReport
    from tests.return_helpers import make_space
    at = case.now
    freeze(patch, at)
    space = make_space("r34d-drill-" + case.name)
    archive = BackupArchive.objects.create(
        scope=BackupArchive.Scope.MAKERSPACE, makerspace=space, status=BackupArchive.Status.AVAILABLE, age_encrypted=True, archive_sha256="a" * 64,
        object_key=f"backup-archives/makerspace/{uuid.uuid4()}.tar.age", expires_at=at + timedelta(days=1), completed_at=at)
    patch.setattr(restore_drill, "throwaway_identity", lambda workdir: (PurePath(workdir, "identity.txt"), "age1stub"))
    patch.setattr(restore_drill, "_download", lambda key, destination: Path(destination).write_bytes(b"not the archive"))
    patch.setattr("apps.backup.operator_notice.notify_superadmins", lambda subject, text, *, event, **_more: 1)
    report = restore_drill.run_drill(archive)
    assert report.outcome == RestoreDrillReport.Outcome.FAILED and report.error_code == "archive_digest_mismatch", (report.outcome, report.error_code)
    assert report.started_at == at and report.finished_at == at, (case.name, report.started_at, report.finished_at)


def _asset(world, value, **fixed):
    from apps.events.models import Event
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    ctx = world.ctx
    event = fill(Event, ctx, makerspace=world.space, status="published", starts_at=value + timedelta(days=30), ends_at=value + timedelta(days=31))
    ident = uuid.uuid4()
    return fill(HackathonParticipantAsset, ctx, event=event, member=world.member, kind="resume", extension="pdf", subtype="pdf",
                declared_bytes=1, effective_cap=1, reserved_bytes=1, state="ready", expires_at=value, actual_bytes=123, sha256="a" * 64, ready_at=value, scan_status="clean",
                object_key=f"final/{ident}", staging_key=f"staging/{ident}", verification_key=f"verification/{ident}", **fixed)


def _rule():
    from apps.backup.object_ownership_registry import FIELD_OBJECT_RULES
    return next(rule for rule in FIELD_OBJECT_RULES if (rule.model_label, rule.field_name) == ("events.HackathonParticipantAsset", "object_key"))


def retained(case, patch):
    from apps.backup.archive_objects import DATASET_SPECS
    from apps.backup.build_errors import BackupBuildError
    from apps.backup.object_reference_legacy import collect_retained
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    at = case.now
    world = mk_world(case)
    asset = _asset(world, at + EDGE)
    spec = DATASET_SPECS.get("events.HackathonParticipantAsset")
    paths = spec[1].any_paths if spec else ("makerspace",)
    freeze(patch, at)
    result = {"private": {}, "public_image": {}}
    assert collect_retained(HackathonParticipantAsset.objects.filter(pk=asset.pk), HackathonParticipantAsset, _rule(), paths, result, None) is True
    captured = result["private"][asset.object_key]
    assert captured["expected_size_bytes"] == 123 and captured["expected_sha256"] == "a" * 64 and captured["makerspace_id"] == world.space.pk, case.name
    HackathonParticipantAsset.objects.filter(pk=asset.pk).update(expires_at=at)
    try:
        collect_retained(HackathonParticipantAsset.objects.filter(pk=asset.pk), HackathonParticipantAsset, _rule(), paths, {"private": {}, "public_image": {}}, None)
    except BackupBuildError as refusal:
        assert "retention-finalization-required" in str(refusal), case.name
        return
    raise AssertionError((case.name, "expected retention-finalization-required"))


def ownership_plan(case, patch):
    from apps.backup.build_errors import BackupBuildError
    from apps.backup.object_reference_capture import build_object_ownership_plan
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    at = case.now
    world = mk_world(case)
    asset = _asset(world, at + EDGE)
    freeze(patch, at)
    site = f"events.HackathonParticipantAsset:{asset.pk}:object_key"
    plan = build_object_ownership_plan()
    assert any(reference.site == site and reference.expected_size_bytes == 123 for reference in plan.references), case.name
    HackathonParticipantAsset.objects.filter(pk=asset.pk).update(expires_at=at)
    try:
        build_object_ownership_plan()
    except BackupBuildError as refusal:
        assert "retention-finalization-required" in str(refusal), case.name
        return
    raise AssertionError((case.name, "expected retention-finalization-required"))


_B = "backup."
CASES = {
    key(_B + "archive_import", "import_disaster_archive"): import_archive,
    key(_B + "backup_control_preflight", "run_restore_preflight"): preflight,
    key(_B + "restore_control_records", "rehydrate_control_record"): rehydrate,
    key(_B + "restore_control_records", "_archive_fields"): archive_fields,
    key(_B + "restore_drill", "run_drill"): drill,
    key(_B + "object_reference_legacy", "collect_retained"): retained,
    key(_B + "object_reference_capture", "build_object_ownership_plan"): ownership_plan,
}
DATABASE_CASES = set(CASES)
