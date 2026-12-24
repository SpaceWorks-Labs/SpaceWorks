"""The nightly schedules and the restore's gate, without a database (backend-B16-r2 F8, F9, F13)."""
from types import SimpleNamespace

import pytest

from apps.backup import space_restore_runner as runner
from config.settings_beat import CELERY_BEAT_SCHEDULE


def _starts(name):
    schedule = CELERY_BEAT_SCHEDULE[name]["schedule"]
    return {hour * 60 + minute for hour in schedule.hour for minute in schedule.minute}


def test_the_platform_backup_has_its_own_minutes_and_starts_first():
    platform, spaces = _starts("scheduled-deployment-backup"), _starts("scheduled-space-backups")
    assert not platform & spaces
    assert min(platform) < min(spaces) and len(platform) > 2
    # A night that started at the last try is followed by one that starts before the spaces do.
    assert any(24 * 60 + start - max(platform) >= 20 * 60 for start in platform if start < min(spaces))


def test_a_refused_try_alerts_only_when_a_night_was_missed():
    from apps.backup.services_runs import MISSED_AFTER
    platform = _starts("scheduled-deployment-backup")
    assert 24 * 60 < MISSED_AFTER.total_seconds() / 60 < 24 * 60 + max(platform)


def test_each_kind_of_backup_failure_has_its_own_alert(monkeypatch):
    from apps.integrations import operation_failure_hooks as hooks
    sent = []
    monkeypatch.setattr(hooks, "safely", lambda **kwargs: sent.append(kwargs))
    hooks.backup(SimpleNamespace(status="failed", scope="makerspace", makerspace_id=4))
    hooks.backup(SimpleNamespace(status="failed"))
    assert [(row["event"], row.get("about_space")) for row in sent] == [("space_backup_failed", 4), ("backup_failed", None)]


@pytest.mark.parametrize("token, opened", [(3, 1), (4, 0)], ids=["own", "taken over"])
def test_the_gate_is_reopened_only_by_its_exact_owner(monkeypatch, token, opened):
    from apps.tenant_migration import source_gate
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    calls, live = [], {"owner_id": "restore", "fencing_token": token}

    def gates(**where):
        assert calls == ["locked"]  # the proof counts only under the lock
        where.pop("makerspace")
        return SimpleNamespace(exists=lambda: where == live)

    monkeypatch.setattr(source_gate, "acquire_exclusive", lambda _pk: calls.append("locked"))
    monkeypatch.setattr(source_gate, "reopen_after_verified_abort", lambda *_args: calls.append("open"))
    monkeypatch.setattr(SourceMigrationGate, "objects", SimpleNamespace(filter=gates))
    runner._reopen_own_gate.__wrapped__(SimpleNamespace(pk=1), SimpleNamespace(owner_id="restore", fencing_token=3), None)
    assert calls.count("open") == opened


def test_a_restore_that_only_misses_files_never_says_nothing_changed(monkeypatch):
    from django.utils import timezone

    from apps.backup import space_restore_notifications as notes
    monkeypatch.setattr(notes, "staff_link", lambda *_args: "/admin")
    op = SimpleNamespace(makerspace=SimpleNamespace(name="Lab"), stage="failed", report={}, snapshot_at=timezone.now())
    op.error_code = "objects_incomplete"
    assert "nothing was changed" not in notes.content(op)["text"]
    op.error_code = "integrity_check_failed"
    assert "nothing was changed" in notes.content(op)["text"]


def test_a_blocked_preview_names_the_person_on_the_admin_page():
    from django.template.loader import get_template

    from apps.backup.space_restore_preview import type_name
    page = get_template("admin/backup/space_restore.html")
    source = page.template.source
    assert "row.username" in source and "outside this space" not in source
    assert type_name("events.EventRegistration") == "Event registrations"


def test_the_missed_backup_alert_says_why(monkeypatch):
    from apps.integrations import operation_failure_hooks as hooks
    from apps.integrations import operational_notice_settings as notices
    sent = []
    monkeypatch.setattr(hooks, "safely", lambda **kwargs: sent.append(kwargs))
    monkeypatch.setattr(notices, "current", dict)
    hooks.scheduled_backup_not_started("backup_busy")
    receipt = SimpleNamespace(makerspace_id=None, meta={"cause": sent[0]["cause"]})
    assert "another backup or restore was still running" in notices.render(receipt, "backup_failed")["text"]
    receipt.meta = {}
    assert "did not start" not in notices.render(receipt, "backup_failed")["text"]
