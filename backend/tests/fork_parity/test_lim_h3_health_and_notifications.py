from datetime import timedelta

import pytest
from celery.signals import heartbeat_sent
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

import config.celery_signals  # noqa: F401 -- register the real worker signal receiver
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations import worker_liveness
from apps.notifications.models import Notification
from tests.modules.switch_matrix_helpers import live_space
from tests.return_helpers import authenticated_client, make_member, make_user


pytestmark = pytest.mark.django_db


def test_celery_heartbeat_changes_the_operator_fact_without_task_traffic(settings, monkeypatch):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_BROKER_URL = "redis://unused.example/0"
    monkeypatch.setattr(worker_liveness, "_next_record", 0)
    now = timezone.now()
    monkeypatch.setattr(worker_liveness.timezone, "now", lambda: now)
    root = make_user("h3-health-root", role=User.Role.SUPERADMIN)
    client = authenticated_client(root)
    url = reverse("admin-platform-dashboard")
    before = client.get(url)
    assert (before.status_code, before.data.get("code")) == (200, None)
    assert before.data["deployment"]["worker_heartbeat"] == {"state": "never", "last_seen_at": None}
    heartbeat_sent.send(sender=object())
    live = client.get(url)
    assert (live.status_code, live.data.get("code")) == (200, None)
    assert live.data["deployment"]["worker_heartbeat"]["state"] == "live"
    assert parse_datetime(live.data["deployment"]["worker_heartbeat"]["last_seen_at"]) == now
    cache.set(worker_liveness.KEY, now - timedelta(minutes=3))
    stale = client.get(url)
    assert (stale.status_code, stale.data.get("code")) == (200, None)
    assert stale.data["deployment"]["worker_heartbeat"]["state"] == "stale"


def test_deprecated_notification_routes_preserve_payloads_scope_and_audited_acknowledgement():
    space = live_space("h3-legacy-feed", {"notifications"}, set())
    away = live_space("h3-legacy-away", {"notifications"}, set())
    manager = make_member("h3-notifications-staff", space)
    client = authenticated_client(manager)
    local = Notification.objects.create(makerspace=space, title="Local", body="Legacy payload")
    foreign = Notification.objects.create(makerspace=away, title="Other space", body="Foreign")
    expected = f'</api/v1/notifications/inbox/{space.pk}>; rel="successor-version"'
    paths = {name: reverse(f"notifications:notifications-{name}", args=[space.pk])
             for name in ("list", "unread-count", "read-all")}
    response = client.get(paths["list"])
    assert (response.status_code, response.data.get("code"), response["Link"]) == (200, None, expected)
    assert response["Deprecation"] == "@1797206400"
    assert [row["id"] for row in response.data["results"]] == [local.pk]
    response = client.get(paths["unread-count"])
    assert (response.status_code, response.data, response["Deprecation"]) == (200, {"count": 1}, "@1797206400")
    response = client.post(reverse("notifications:notifications-read", args=[space.pk, foreign.pk]))
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    response = client.post(paths["read-all"])
    assert (response.status_code, response.data, response["Link"]) == (200, {"updated": 1}, expected)
    assert AuditLog.objects.filter(action="notification.read_all", makerspace=space, actor=manager).count() == 1
    foreign.refresh_from_db()
    assert foreign.read_at is None
