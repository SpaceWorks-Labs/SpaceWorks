"""Restore preflight, durable staging intents and settled rollback cleanup."""
from datetime import timedelta
import hashlib
import os
import uuid

import pytest
from django.core.management.base import CommandError
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import storage
from apps.backup.models import DeploymentRecoveryState, RestoreOperation, RestoreRollbackObject
from tests.backup.test_object_restore import restore_fixture
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import StorageFault, exact_error, invoke_failure
from tests.census.completion_storage_contract_D06 import install
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_backup, pytest.mark.area_platform]
OWNERS = {
    "apps/backup/backup_control_preflight.py": ("_validate_legacy",),
    "apps/backup/managed/staging.py": ("store",),
    "apps/backup/object_restore_cleanup.py": ("_clean",),
    "apps/operations/cloud_quotas/transport.py": ("_copy_size",),
}


class CleanupDiagnosticFailure(AssertionError):
    pass


def prepare(site, injected, monkeypatch, settings, tmp_path):
    monkeypatch.setattr(storage, "client", lambda **kw: injected.sdk)
    monkeypatch.setattr(storage, "private_client", lambda **kw: injected.sdk)
    settings.BACKUP_OPS_DIR = str(tmp_path)
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    monkeypatch.setenv("SPACEWORKS_DEPLOYMENT_MODE", "host")
    monkeypatch.setenv("SPACEWORKS_DEPLOYMENT_PROFILE", "full")
    if site.owner == "_copy_size":
        from apps.operations.cloud_quotas.transport import _copy_size
        params = {"CopySource": {"Bucket": "private", "Key": "existing"}}
        before = params.copy()
        def check():
            assert params == before
        return lambda: _copy_size(injected.sdk, params), type(injected.error), check
    restore, space = restore_fixture()
    snapshots = list(RestoreOperation.objects.order_by("pk").values())
    if site.owner == "_validate_legacy":
        from apps.backup import backup_control_preflight as preflight
        from apps.backup.management.commands.backup_preflight import build_info, check_setting_policies
        from apps.backup.settings_policy import POLICIES
        facts = {name: {"value": os.environ.get(name, ""), "configured": bool(os.environ.get(name)),
                 "fingerprint": hashlib.sha256(os.environ.get(name, "").encode()).hexdigest()}
                 for name in POLICIES}
        # This models installed binaries at the discovery seam. No subprocess is
        # executed; the real mount, version, build and settings checks still run.
        monkeypatch.setattr(preflight.shutil, "which", lambda name: "/usr/bin/" + name)
        manifest = {"postgres": {"source_server_major": 14}, "build": build_info(), "settings": facts}
        call = lambda: preflight._validate_legacy(restore, manifest, bundle_path=None,
            current_oci_digest="", build_info=build_info, check_setting_policies=check_setting_policies)
        expected = CommandError
    elif site.owner == "store":
        from apps.backup.managed import staging
        from apps.backup.managed.models_staging import ManagedStagedObject
        install(tmp_path, settings, injected.sdk)
        path = tmp_path / "ciphertext.age"
        path.write_bytes(b"encrypted test payload")
        owner = uuid.uuid4()
        audits = set(AuditLog.objects.values_list("pk", flat=True))
        def check():
            row = ManagedStagedObject.objects.get(owner=owner, label="census")
            assert (row.available, row.selected, row.deleted_at, row.delete_requested_at) == (False, False, None, None)
            assert (row.size, row.sha256) == (path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
            assert list(AuditLog.objects.exclude(pk__in=audits).values_list("action", flat=True)) == ["deployment.staging_created"]
            assert injected.sdk.get_object.call_count == 0
            assert injected.sdk.close.call_count == 1
            assert list(RestoreOperation.objects.order_by("pk").values()) == snapshots
        return lambda: staging.store(path, owner=owner, label="census"), type(injected.error), check
    else:
        from apps.backup.object_restore_cleanup import cleanup_expired_rollback_objects
        restore.stage = RestoreOperation.Stage.COMPLETED
        restore.save(update_fields=["stage"])
        DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
        row = RestoreRollbackObject.objects.create(restore=restore, makerspace=space,
            bucket_kind="private", source_key="retained/source", source_version_id="original-v1",
            size_bytes=4, expires_at=timezone.now() - timedelta(seconds=1))
        before = RestoreRollbackObject.objects.filter(pk=row.pk).values().get()
        snapshots = list(RestoreOperation.objects.order_by("pk").values())
        def check():
            assert RestoreRollbackObject.objects.filter(pk=row.pk).values().get() == before
            assert list(RestoreOperation.objects.order_by("pk").values()) == snapshots
            assert injected.sdk.close.call_count == 1
        return cleanup_expired_rollback_objects, None, check
    def check():
        assert list(RestoreOperation.objects.order_by("pk").values()) == snapshots
    return call, expected, check


@pytest.mark.parametrize("site,fault", [(s, f) for s in sites_for("maintenance_storage_completion") for f in FAULTS],
                         ids=lambda value: getattr(value, "key", value))
def test_maintenance_failure_keeps_recovery_material(site, fault, monkeypatch, settings, tmp_path):
    injected = StorageFault(site, fault)
    call, expected, check = prepare(site, injected, monkeypatch, settings, tmp_path)
    before = list(AuditLog.objects.order_by("pk").values())
    result, error = invoke_failure(call, injected)
    if expected is None:
        assert (result, error) == (0, None)
    else:
        exact_error(error, expected)
        assert result is None
    check()
    if site.owner != "store":
        assert list(AuditLog.objects.order_by("pk").values()) == before


def test_settled_cleanup_retains_retry_receipt_and_reports_failure(monkeypatch, settings, tmp_path, caplog):
    site = next(s for s in sites_for("maintenance_storage_completion") if s.owner == "_clean")
    injected = StorageFault(site, "timeout")
    call, expected, check = prepare(site, injected, monkeypatch, settings, tmp_path)
    result, error = invoke_failure(call, injected)
    assert (result, error, expected) == (0, None, None)
    check()
    logs = [r for r in caplog.records if r.name == "apps.backup.object_restore_cleanup"
            and r.__dict__.get("error_code") == "storage_unavailable"]
    if len(logs) != 1:
        raise CleanupDiagnosticFailure("Expected one sanitized cleanup failure diagnostic")
