"""Flow evidence that needs a database (kept out of the database-free citation gate)."""
import pytest


@pytest.mark.django_db
def test_backup_control_preflight_can_rerun_without_advancing_the_restore(tmp_path, monkeypatch, settings):
    from io import StringIO

    from django.core.management import call_command

    from apps.audit.models import AuditLog
    from apps.backup.management.commands.backup_control import Command
    from apps.backup.models import RestoreOperation
    from tests.backup.import_preflight_test_support import SOURCE_HASH
    from tests.backup.test_archive_manifest_v3 import _permit_remaining_preflight
    from tests.fork_parity.test_fx_l_backup import _selected_restore

    fixture, restore = _selected_restore(tmp_path)
    _permit_remaining_preflight(monkeypatch, settings, tmp_path)
    monkeypatch.setattr(Command, "_build_info", staticmethod(lambda: {"source_hash": SOURCE_HASH}))
    args = ("backup_control", "preflight", str(restore.pk), "--encrypted-file", str(fixture.encrypted),
            "--decrypted-bundle", str(fixture.bundle))

    output = StringIO()
    call_command(*args, stdout=output)
    restore.refresh_from_db()
    assert (output.getvalue().strip(), restore.stage) == ("preflight-ok", RestoreOperation.Stage.PREFLIGHT)
    heartbeat = restore.supervisor_heartbeat_at
    assert heartbeat is not None
    audits = AuditLog.objects.filter(action="backup.restore_stage_changed", target_id=str(restore.pk))
    assert audits.get().meta == {"before": "claimed", "after": "preflight"}

    replay = StringIO()
    call_command(*args, stdout=replay)
    restore.refresh_from_db()
    assert (replay.getvalue(), restore.stage, restore.supervisor_heartbeat_at) == (
        output.getvalue(), RestoreOperation.Stage.PREFLIGHT, heartbeat,
    )
    assert audits.count() == 1
