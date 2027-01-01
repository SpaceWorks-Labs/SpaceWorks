"""A stopped backup schedule is found by the web process and told once a day (decision 2286)."""
from contextlib import nullcontext
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.models import User
from apps.backup.models import PlatformBackupSettings
from apps.operations import operator_alerts
from apps.operations.models_scheduling import PeriodicTaskRun


@pytest.fixture
def inline(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.DEBUG = True  # mail counts as set up with the test outbox only then
    monkeypatch.setattr(operator_alerts, "_start", lambda job: job())
    operator_alerts.cache.delete(operator_alerts.CACHE_KEY)
    operator_alerts.cache.delete(CLOCK)


CLOCK = "operations:operator-alerts:clock"


def _running_for(age):
    """As if this server had been running normally for ``age``, last seen just now."""
    from apps.backup.models import DeploymentRecoveryState

    now = timezone.now()
    row = DeploymentRecoveryState.objects.filter(pk=1).values_list("auth_generation", flat=True).first()
    operator_alerts.cache.set(CLOCK, {"since": now - age, "seen": now, "generation": str(row)})


def _owner(**extra):
    return User.objects.create(username="owner", email="owner@example.org", is_superuser=True, is_staff=True,
                               role=User.Role.SUPERADMIN, account_kind="platform", **extra)


def _backups(age):
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={
        "automatic_backups_enabled": True, "last_success_at": timezone.now() - age})


@pytest.mark.django_db
def test_an_overdue_backup_mails_the_unverified_owner_once_across_checks(inline):
    _owner()
    other = User.objects.create(username="second", email="second@example.org", is_superuser=True,
                                role=User.Role.SUPERADMIN, account_kind="platform")
    _backups(timedelta(days=4))
    _running_for(timedelta(days=4))
    assert operator_alerts.check()["backup"] == "overdue"
    operator_alerts.cache.delete(operator_alerts.CACHE_KEY)  # another process, same database
    operator_alerts.check()
    assert [message.to for message in mail.outbox] == [["owner@example.org"]]
    assert other.email not in str([message.to for message in mail.outbox])


@pytest.mark.django_db
def test_backups_switched_off_are_said_but_not_mailed(inline):
    _owner()
    PeriodicTaskRun.objects.create(name="reminder-sweep")
    assert operator_alerts.check() == {"backup": "off", "scheduler": "ok"}
    assert mail.outbox == []


@pytest.mark.django_db
def test_a_silent_scheduler_is_found_and_a_new_install_is_not_alarmed(inline):
    start = timezone.now()
    assert operator_alerts.evaluate(start)["scheduler"] == "ok"
    # The readiness probe keeps asking while the server runs.
    for minutes in range(20, 141, 20):
        found = operator_alerts.evaluate(start + timedelta(minutes=minutes))["scheduler"]
    assert found == "silent"


def _stale_database(monkeypatch, settings, mode="normal"):
    """Rows as old as a restored or switched-off server leaves them, without a database."""
    old = timezone.now() - timedelta(days=30)
    rows = type("Rows", (), {"filter": lambda self, **k: self,
                             "aggregate": lambda self, **k: {"latest": old},
                             "first": lambda self: type("Config", (), {
                                 "automatic_backups_enabled": True, "last_success_at": old})()})()
    model = type("Model", (), {"objects": rows})
    state = {"mode": mode, "generation": "first"}
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    monkeypatch.setattr(operator_alerts, "PeriodicTaskRun", model)
    monkeypatch.setattr("apps.backup.models.PlatformBackupSettings", model)
    monkeypatch.setattr(operator_alerts, "_recovery", lambda: (state["mode"], state["generation"]),
                        raising=False)
    operator_alerts.cache.delete(CLOCK)
    return state


def _probed(start, hours, every=timedelta(minutes=20)):
    now = start
    while now <= start + timedelta(hours=hours):
        found, now = operator_alerts.evaluate(now), now + every
    return found


QUIET = {"backup": "ok", "scheduler": "ok"}


def test_after_a_start_the_clock_begins_then(monkeypatch, settings):
    _stale_database(monkeypatch, settings)
    start = timezone.now()
    assert operator_alerts.evaluate(start) == QUIET
    # A missed run gets two hours to catch up; the old backup is then said at once.
    assert _probed(start, 2) == QUIET
    assert _probed(start + timedelta(hours=2), 1) == {"backup": "overdue", "scheduler": "silent"}


def test_hourly_restarts_do_not_reset_the_clock_but_being_off_does(monkeypatch, settings):
    _stale_database(monkeypatch, settings)
    start = timezone.now()
    # Each restart leaves the server unseen for a few minutes.
    for hour in range(4):
        found = _probed(start + timedelta(hours=hour), 0.75, every=timedelta(minutes=5))
    assert found["scheduler"] == "silent"
    assert operator_alerts.evaluate(start + timedelta(hours=8)) == QUIET


def test_nothing_is_said_during_a_restore_and_the_clock_begins_after_it(monkeypatch, settings):
    state = _stale_database(monkeypatch, settings)
    start = timezone.now()
    _probed(start, 3)
    state["mode"] = "quarantined"
    assert operator_alerts.evaluate(start + timedelta(hours=3)) == QUIET
    state["mode"] = "normal"
    assert operator_alerts.evaluate(start + timedelta(hours=3, minutes=10)) == QUIET
    # A restore nobody saw the gate of is still told by its new generation.
    _probed(start + timedelta(hours=4), 3)
    state["generation"] = "second"
    assert operator_alerts.evaluate(start + timedelta(hours=7, minutes=10)) == QUIET


def _marker(monkeypatch):
    """The day's marker row as a plain value, without a database."""
    marker = {}

    class Rows:
        def get_or_create(self, name, defaults):
            marker.setdefault("at", defaults["last_run_at"])

        def filter(self, name, last_run_at__lte=None, last_run_at=None):
            def update(**values):
                if (last_run_at__lte is not None and marker["at"] > last_run_at__lte) or (
                        last_run_at is not None and marker["at"] != last_run_at):
                    return 0
                marker["at"] = values["last_run_at"]
                return 1

            return type("Query", (), {"update": staticmethod(update)})()

    monkeypatch.setattr(operator_alerts, "PeriodicTaskRun", type("Model", (), {"objects": Rows()}))
    return marker


OVERDUE = {"backup": "overdue", "scheduler": "ok"}


def _claimable(marker, at):
    return marker["at"] <= at - timedelta(hours=24)


@pytest.mark.parametrize("enabled", [True, False])
def test_a_mail_that_cannot_be_handed_over_is_tried_again_after_a_pause(monkeypatch, enabled):
    marker = _marker(monkeypatch)

    def broken():
        raise RuntimeError("provider settings")

    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: enabled)
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", broken)
    monkeypatch.setattr(operator_alerts, "recipients", lambda: [])
    now = timezone.now()
    if enabled:
        with pytest.raises(RuntimeError):
            operator_alerts.notify(OVERDUE, now)
    else:
        operator_alerts.notify(OVERDUE, now)
    assert not _claimable(marker, now + timedelta(minutes=30))
    assert _claimable(marker, now + timedelta(hours=1))


def test_the_mail_says_how_to_stop_it(monkeypatch):
    _marker(monkeypatch)
    sent = []
    owner = type("Owner", (), {"email": "owner@example.org", "preferred_language": ""})()
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (None, "server@example.org"))
    monkeypatch.setattr("config.locale_resolution.override_for", lambda *_rest, **_: nullcontext())
    monkeypatch.setattr(operator_alerts, "recipients", lambda: [owner])
    monkeypatch.setattr(operator_alerts, "_start", lambda job: job())
    monkeypatch.setattr(operator_alerts, "_send", lambda messages, at: sent.extend(messages))
    operator_alerts.notify(OVERDUE, timezone.now())
    assert "Backup & restore" in sent[0].body
    assert "untick \"Deployment backup failed\"" in sent[0].body


def test_a_server_off_every_night_is_still_told_its_backup_stopped(monkeypatch, settings):
    clock, marker, sent = {"now": timezone.now()}, {}, []
    _stale_database(monkeypatch, settings)

    class Rows:
        def get_or_create(self, name, defaults):
            marker.setdefault("at", defaults["last_run_at"])

        def filter(self, name=None, name__in=None, last_run_at__lte=None):
            def update(**values):
                if marker["at"] > last_run_at__lte:
                    return 0
                marker["at"] = values["last_run_at"]
                return 1

            return type("Query", (), {"update": staticmethod(update),  # the other jobs do run
                                      "aggregate": staticmethod(lambda **_: {"latest": clock["now"]})})()

    monkeypatch.setattr(operator_alerts, "PeriodicTaskRun", type("Model", (), {"objects": Rows()}))
    monkeypatch.setattr(operator_alerts, "timezone", type("Clock", (), {"now": lambda self: clock["now"]})())
    monkeypatch.setattr(operator_alerts, "_messages", lambda state: ["mail"])
    monkeypatch.setattr(operator_alerts, "_start", lambda job: job())
    monkeypatch.setattr(operator_alerts, "_send", lambda messages, at: sent.extend(messages))
    start = clock["now"]
    for day in range(2):  # eight hours on, sixteen off
        for step in range(25):
            clock["now"] = start + timedelta(days=day, minutes=20 * step)
            operator_alerts.cache.delete(operator_alerts.CACHE_KEY)
            banner = operator_alerts.check()
            if step == 0:
                assert banner == QUIET
        assert banner == {"backup": "overdue", "scheduler": "ok"}
        assert len(sent) == day + 1  # one mail a day


def test_managed_hosting_leaves_backups_to_the_provider(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    rows = type("Rows", (), {"filter": lambda self, **k: self,
                             "aggregate": lambda self, **k: {"latest": timezone.now()}})()
    monkeypatch.setattr(operator_alerts, "PeriodicTaskRun", type("Model", (), {"objects": rows}))
    monkeypatch.setattr(operator_alerts, "_recovery", lambda: ("normal", None))
    assert operator_alerts.evaluate() == {"backup": "external", "scheduler": "ok"}


def test_a_failing_check_never_reaches_the_request(monkeypatch):
    operator_alerts.cache.delete(operator_alerts.CACHE_KEY)

    def broken():
        raise RuntimeError("no database")

    monkeypatch.setattr(operator_alerts, "evaluate", broken)
    assert operator_alerts.check() is None
