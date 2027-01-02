"""The superadmins get one mail a day about failing checks (persona-fx-backup F4). No database."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.operations import platform_checks, platform_host_signals, problem_digest

NOW = timezone.now()


def row(key, status, message="words", space=None):
    return platform_checks.result(key, status, message, "/x", space)


@pytest.fixture
def digest(monkeypatch):
    """The real choice of what to mail and when; only the row lock, the mail and the audit row are replaced."""
    cache.delete(problem_digest.SEEN_KEY)
    state = SimpleNamespace(mails=[], audits=[], last=None, takes=1, server=True)
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: state.server)

    def claim(now):
        if state.last and now - state.last < problem_digest.ONCE_A:
            return False
        state.last = now
        return True

    monkeypatch.setattr(problem_digest, "_claim", claim)
    monkeypatch.setattr(problem_digest, "recipients", lambda: [SimpleNamespace(email="root@example.org")])
    monkeypatch.setattr(problem_digest, "PeriodicTaskRun", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(update=lambda **kw: setattr(state, "last", kw["last_run_at"])))))
    monkeypatch.setattr(problem_digest.audit, "record", lambda actor, action, **kw: state.audits.append((action, kw["meta"])))

    def mail(subject, text, *, event, emails=None, queued=False):
        state.mails.append((text, emails))
        return state.takes

    monkeypatch.setattr("apps.backup.operator_notice.notify_superadmins", mail)
    state.run = lambda rows, after=timedelta(): problem_digest.send_problem_digest(
        {"results": rows, "checked_at": NOW + after})
    yield state
    cache.delete(problem_digest.SEEN_KEY)


def test_an_error_is_mailed_once_a_day_and_audited(digest):
    failing = [row("offsite", "error", "The copy failed."), row("domain", "ok")]
    assert digest.run(failing) == 1
    assert digest.run(failing, timedelta(hours=23)) == 0
    assert digest.run(failing, timedelta(hours=24)) == 1
    assert len(digest.mails) == 2 and digest.mails[0][1] == ["root@example.org"]
    assert "- The copy failed." in digest.mails[0][0] and "/admin/platform-dashboard" in digest.mails[0][0]
    assert digest.audits[0] == ("backup.operator_notice_sent", {
        "notice": "platform_problems", "scope": "deployment", "recipients": 1})


def test_a_warning_is_mailed_once_and_only_when_it_lasts(digest):
    warning = [row("disk_space", "warn", "10 % free")]
    assert digest.run(warning) == 0
    assert digest.run(warning, timedelta(hours=5)) == 0
    assert digest.run(warning, timedelta(hours=6)) == 1
    assert digest.run(warning, timedelta(days=3)) == 0
    assert digest.run([row("disk_space", "ok")], timedelta(days=4)) == 0  # fine again, so it starts over
    assert digest.run(warning, timedelta(days=5)) == 0
    assert digest.run(warning, timedelta(days=5, hours=6)) == 1


def test_a_passing_state_and_problems_with_their_own_mail_send_nothing(digest):
    assert digest.run([row("offsite", "warn", "Waiting to upload")]) == 0
    assert digest.run([row("offsite", "ok")], timedelta(minutes=15)) == 0
    assert digest.run([row("offsite", "warn", "Waiting to upload")], timedelta(hours=8)) == 0
    assert digest.run([row("backup", "error")], timedelta(hours=9)) == 0
    assert digest.mails == [] and digest.audits == []


def test_a_mail_that_did_not_leave_is_tried_again_in_an_hour(digest):
    digest.takes = 0
    failing = [row("offsite", "error")]
    assert digest.run(failing) == 0 and digest.audits == []
    digest.takes = 1
    assert digest.run(failing, timedelta(minutes=45)) == 0
    assert digest.run(failing, timedelta(hours=1)) == 1


def test_a_failing_mail_never_stops_the_check(digest, monkeypatch):
    monkeypatch.setattr(problem_digest, "recipients", lambda: 1 / 0)
    assert digest.run([row("offsite", "error")]) == 0


@pytest.mark.parametrize("free, status", [(4.9, "error"), (5, "warn"), (10, "warn"), (15, "ok")])
def test_disk_space(monkeypatch, settings, tmp_path, free, status):
    (tmp_path / "work").mkdir()
    settings.BACKUP_OPS_DIR, settings.SPACEWORKS_DEPLOYMENT_MODE = str(tmp_path), "host"
    monkeypatch.setattr(platform_host_signals.shutil, "disk_usage", lambda path: SimpleNamespace(
        total=1000, free=900 if "work" in str(path) else free * 10))  # the fuller disk counts
    (found,) = platform_checks.disk_check(platform_host_signals.disk_snapshot(), NOW)
    assert found["status"] == status


def test_a_deployment_without_a_server_disk_is_not_checked(settings, tmp_path):
    settings.BACKUP_OPS_DIR, settings.SPACEWORKS_DEPLOYMENT_MODE = str(tmp_path), "host"
    assert platform_checks.disk_check(platform_host_signals.disk_snapshot(), NOW) == []


def test_a_missing_mail_server_warns():
    assert platform_checks.platform_email_check({"configured": False}, NOW)[0]["status"] == "warn"
    assert platform_checks.platform_email_check({"configured": True}, NOW)[0]["status"] == "ok"


# One old failure is not an outage (persona-fx-backup-r2 F2). The health data has the shape integration_snapshot gives.
SPACE = SimpleNamespace(pk=1, name="Lab", slug="lab", enabled_modules=["email", "telegram"])


def email_row(now, failed_at, sent_at):
    return platform_checks.email_check({"space": SPACE, "health": {
        "email": {"status": "ok", "failed": 1, "last_failure": {"created_at": failed_at}, "last_sent_at": sent_at},
        "smtp": {"status": "ok", "configured": True}}}, now)


def telegram_row(now, failed_at, sent_at, room=True):
    sends = {"failed": 1, "last_failure": {"at": failed_at}, "last_sent_at": sent_at, "configured": True}
    chat = {"status": "ok", "destinations": [{"channel": "telegram", "is_active": True, **sends}] if room else [],
            "legacy_deliveries": {} if room else {"telegram": sends}}
    return platform_checks.telegram_check({"space": SPACE, "health": {
        "telegram": {"status": "ok", "configured": True}, "chat_destinations": chat}}, now)


@pytest.mark.parametrize("check", [email_row, telegram_row, lambda *times: telegram_row(*times, room=False)])
def test_one_old_failure_is_mailed_once_and_not_every_day(digest, check):
    failed, sent = NOW - timedelta(days=3), NOW - timedelta(days=2)
    assert check(NOW, failed, sent)[0]["status"] == "warn"
    for hours in range(0, 97, 6):
        now = NOW + timedelta(hours=hours)
        digest.run(check(now, failed, sent), timedelta(hours=hours))
    assert len(digest.mails) == 1


@pytest.mark.parametrize("check", [email_row, telegram_row])
def test_a_server_that_refuses_everything_stays_an_error(check):
    assert check(NOW, NOW - timedelta(minutes=5), None)[0]["status"] == "error"
    assert check(NOW, NOW - timedelta(minutes=5), NOW - timedelta(days=1))[0]["status"] == "error"
    assert check(NOW, NOW - timedelta(minutes=5), NOW)[0]["status"] == "warn"  # one mail left after it


# Backups that are switched off (persona-fx-backup-r2 F3).
OFF = {"has_error": False, "status": "never", "automatic_enabled": False, "taken_elsewhere": False,
       "last_success_at": None, "cadence_minutes": 1440}


@pytest.mark.parametrize("last_run", [{}, {"has_error": True, "status": "failed"}])  # switched off after a failure: r3 F2
def test_backups_that_are_off_are_mailed_once_and_then_rarely(digest, last_run):
    off = platform_checks.backup_check({**OFF, **last_run}, NOW)
    assert digest.run(off) == 0
    assert digest.run(off, timedelta(hours=6)) == 1
    assert "Automatic backups are off." in digest.mails[0][0]
    assert "BACKUPS_TAKEN_ELSEWHERE=true" in digest.mails[0][0]  # how to say "I back up another way"
    assert digest.run(off, timedelta(days=1, hours=6)) == 0
    assert digest.run(off, timedelta(days=30, hours=5)) == 0
    assert digest.run(off, timedelta(days=30, hours=6)) == 1


@pytest.mark.parametrize("changes", [
    {"taken_elsewhere": True}, {"taken_elsewhere": True, "has_error": True},  # an old error of a switch that is off
    {"status": "deployment_backup_requires_host_supervisor"}])
def test_backups_made_another_way_are_no_problem(digest, changes):
    rows = platform_checks.backup_check({**OFF, **changes}, NOW)
    assert rows[0]["status"] == "ok"
    assert digest.run(rows) == digest.run(rows, timedelta(hours=7)) == 0


@pytest.mark.parametrize("changes", [
    {"automatic_enabled": True, "has_error": True, "status": "failed"},
    {"automatic_enabled": True, "last_success_at": NOW - timedelta(days=9)},
    {"automatic_enabled": True, "last_success_at": NOW - timedelta(days=2)}, {"automatic_enabled": True}])
def test_a_failed_or_overdue_backup_keeps_its_own_mail(digest, changes):
    rows = platform_checks.backup_check({**OFF, **changes}, NOW)
    assert rows[0]["status"] in {"warn", "error"}
    assert digest.run(rows) == digest.run(rows, timedelta(hours=7)) == 0


@pytest.mark.parametrize("elsewhere, expected", [(False, "off"), (True, "external")])
def test_the_console_notice_knows_it_too(monkeypatch, settings, elsewhere, expected):
    from apps.operations import operator_alerts

    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.BACKUPS_TAKEN_ELSEWHERE = "host", elsewhere
    monkeypatch.setattr(operator_alerts, "_running_since", lambda now: None)
    monkeypatch.setattr("apps.backup.models.PlatformBackupSettings.objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(first=lambda: None)))
    assert operator_alerts.evaluate(NOW)["backup"] == expected


def test_without_a_mail_server_nothing_counts_as_told(digest):
    """The warning found first is mailed as soon as mail works (persona-fx-backup-r2 F7)."""
    digest.server = False
    warning = [row("disk_space", "warn", "10 % free")]
    assert digest.run(warning) == digest.run(warning, timedelta(hours=7)) == 0
    assert digest.mails == [] and digest.last is None
    digest.server = True
    assert digest.run(warning, timedelta(hours=7, minutes=15)) == 1
