"""A stopped backup schedule is found by the web process and told once a day (decision 2286)."""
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
    monkeypatch.setattr(operator_alerts, "_start", lambda job: job())
    operator_alerts.cache.delete(operator_alerts.CACHE_KEY)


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
    assert operator_alerts.evaluate()["scheduler"] == "ok"
    later = timezone.now() + timedelta(hours=3)
    assert operator_alerts.evaluate(later)["scheduler"] == "silent"


def test_managed_hosting_leaves_backups_to_the_provider(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    rows = type("Rows", (), {"filter": lambda self, **k: self,
                             "aggregate": lambda self, **k: {"latest": timezone.now()}})()
    monkeypatch.setattr(operator_alerts, "PeriodicTaskRun", type("Model", (), {"objects": rows}))
    assert operator_alerts.evaluate() == {"backup": "external", "scheduler": "ok"}


def test_a_failing_check_never_reaches_the_request(monkeypatch):
    operator_alerts.cache.delete(operator_alerts.CACHE_KEY)

    def broken():
        raise RuntimeError("no database")

    monkeypatch.setattr(operator_alerts, "evaluate", broken)
    assert operator_alerts.check() is None
