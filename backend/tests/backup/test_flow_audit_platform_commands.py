"""FLOW-PLATFORM: the operator commands that had no refusal proof, each run twice (decision 1123).

States for a command: `run` (the first call) and `rerun_idempotent` (the same call again changes nothing more).
All four are host-side or maintenance tools that must fail closed with a generic error and leave no partial output.
"""
import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup import settings_policy
from apps.backup.management.commands import backup_preflight
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models import TenantImportJob
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = pytest.mark.django_db
Policy = settings_policy.Policy


def _patch_policies(monkeypatch, **policies):
    monkeypatch.setattr(backup_preflight, "POLICIES", policies)


def test_backup_preflight_blocks_a_restore_blocking_mismatch_and_only_warns_on_the_rest(monkeypatch, capsys):
    _patch_policies(
        monkeypatch,
        FLOW_BLOCKING=settings_policy.SettingPolicy(Policy.VALUE_COMPARISON, blocks_restore=True),
        FLOW_SOFT=settings_policy.SettingPolicy(Policy.VALUE_COMPARISON),
        FLOW_SKIPPED=settings_policy.SettingPolicy(Policy.EXCLUDED, blocks_restore=True))
    monkeypatch.setenv("FLOW_BLOCKING", "now")
    monkeypatch.setenv("FLOW_SOFT", "now")
    monkeypatch.setenv("FLOW_SKIPPED", "now")
    for _ in range(2):  # a rerun is the same refusal
        with pytest.raises(CommandError, match="FLOW_BLOCKING"):
            backup_preflight.check_setting_policies({"FLOW_BLOCKING": {"value": "then"}, "FLOW_SOFT": {"value": "now"}})
    capsys.readouterr()
    for _ in range(2):  # only the non-blocking one differs: a warning, no refusal
        backup_preflight.check_setting_policies({"FLOW_BLOCKING": {"value": "now"}, "FLOW_SOFT": {"value": "then"}})
    assert "FLOW_SOFT" in capsys.readouterr().err
    for _ in range(2):  # everything matches: silent
        backup_preflight.check_setting_policies({"FLOW_BLOCKING": {"value": "now"}, "FLOW_SOFT": {"value": "now"}})
    assert capsys.readouterr().err == ""


def test_recover_managed_capture_is_managed_only_and_superadmin_only(settings):
    root = superadmin("capture-root")
    plain = User.objects.create_user(username="capture-plain")
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    for _ in range(2):
        with pytest.raises(CommandError, match="managed-only"):
            call_command("recover_managed_capture", "--describe", f"--actor-id={root.pk}", stdout=io.StringIO())
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    for _ in range(2):
        with pytest.raises(CommandError, match="refused"):
            call_command("recover_managed_capture", "--describe", f"--actor-id={plain.pk}", stdout=io.StringIO())
    with pytest.raises(CommandError):  # neither --owner nor --describe
        call_command("recover_managed_capture", f"--actor-id={root.pk}", stdout=io.StringIO())
    assert not AuditLog.objects.filter(action="deployment.capture_reconciled").exists()


def test_the_portable_export_refuses_before_writing_anything(tmp_path):
    Makerspace.objects.create(name="Dump Lab", slug="dump-lab")
    root = superadmin("dump-root")
    plain = User.objects.create_user(username="dump-plain")
    existing = tmp_path / "exists.tar.age"
    existing.write_bytes(b"keep me")
    base = ["export_portable_tenant_dump", "--makerspace=dump-lab", "--recipient=age1xyz"]
    cases = [
        [*base, f"--actor-id={plain.pk}", f"--output={tmp_path / 'a.tar.age'}"],  # not a superadmin
        [*base, f"--actor-id={root.pk}", f"--output={existing}"],  # output already exists
        [*base, f"--actor-id={root.pk}", f"--output={tmp_path / 'no-dir' / 'a.tar.age'}"],  # no parent directory
        ["export_portable_tenant_dump", "--makerspace=missing-lab", "--recipient=age1xyz", f"--actor-id={root.pk}",
         f"--output={tmp_path / 'b.tar.age'}"],  # unknown space
    ]
    for args in cases * 2:
        with pytest.raises(CommandError, match="Portable export refused"):
            call_command(*args, stdout=io.StringIO())
    assert existing.read_bytes() == b"keep me"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["exists.tar.age"]


def test_the_portable_import_refuses_a_missing_archive_bad_decisions_and_an_unknown_actor(tmp_path):
    root = superadmin("import-root")
    archive = tmp_path / "move.tar.age"
    archive.write_bytes(b"not an archive")
    decisions = tmp_path / "decisions.json"
    decisions.write_text("{not json", encoding="utf-8")
    digest = "0" * 64
    for _ in range(2):
        with pytest.raises(CommandError, match="--archive"):
            call_command("import_portable_tenant_dump", f"--archive={tmp_path / 'absent'}", f"--sha256={digest}",
                         f"--actor-id={root.pk}", stdout=io.StringIO())
        with pytest.raises(CommandError, match="decisions_unreadable"):
            call_command("import_portable_tenant_dump", f"--archive={archive}", f"--sha256={digest}",
                         f"--actor-id={root.pk}", f"--decisions={decisions}", stdout=io.StringIO())
        with pytest.raises(CommandError, match="active platform superadmin"):
            call_command("import_portable_tenant_dump", f"--archive={archive}", f"--sha256={digest}",
                         "--actor-id=999999", stdout=io.StringIO())
    assert not TenantImportJob.objects.exists()


def test_backup_keys_status_is_read_only_and_rerun_identical_while_a_write_needs_the_superadmin():
    root = superadmin("keys-cmd-root")
    plain = User.objects.create_user(username="keys-cmd-plain")
    before = AuditLog.objects.count()
    first, second = io.StringIO(), io.StringIO()
    call_command("backup_keys", "status", stdout=first)
    call_command("backup_keys", "status", stdout=second)
    assert first.getvalue() == second.getvalue() and AuditLog.objects.count() == before
    for _ in range(2):  # a rerun is the same refusal
        with pytest.raises(CommandError, match="--actor-id"):
            call_command("backup_keys", "rotate", "--kind=platform", f"--actor-id={plain.pk}", stdout=io.StringIO())
        with pytest.raises(CommandError, match="--actor-id"):
            call_command("backup_keys", "purge", f"--actor-id={plain.pk}", stdout=io.StringIO())
        with pytest.raises(CommandError, match="--kind"):
            call_command("backup_keys", "rotate", f"--actor-id={root.pk}", stdout=io.StringIO())
        with pytest.raises(CommandError, match="--archive"):
            call_command("backup_keys", "purge", f"--actor-id={root.pk}", "--archive=00000000-0000-0000-0000-000000000000",
                         stdout=io.StringIO())
    assert AuditLog.objects.count() == before
