"""Stored analytics connection survives admission changes without DDL or secret disclosure."""
from unittest.mock import Mock

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.analytics.models import AnalyticsConnection
from apps.audit.models import AuditLog
from tests.inventory.test_creator_limit_concurrency_cx7 import callers
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_analytics]


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_analytics_summary_off_on_keeps_the_same_connection_and_no_credentials_or_ddl(surface, settings, monkeypatch):
    space = make_space("wp6-analytics-cycle")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"analytics"})
    space.save(update_fields=["enabled_modules"])
    row = AnalyticsConnection.objects.create(makerspace=space,
        metabase_url="https://analytics.example.test", dashboards=[{"id": 7, "title": "ورشة 🔧"}])
    row.set_embed_secret("wp6-private-embed-secret-32-characters")
    row.save()
    retained = AnalyticsConnection.objects.filter(pk=row.pk).values().get()
    ddl = Mock(side_effect=AssertionError("A summary must never provision a database role"))
    monkeypatch.setattr("apps.analytics.provisioning.ensure_login", ddl)
    monkeypatch.setattr("apps.analytics.provisioning.availability", lambda: (True, ""))
    client = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("admin-makerspace-analytics", args=[space.pk])
    before = AuditLog.objects.count()
    first = client.get(url)
    assert first.status_code == 200, first.data
    assert first.data["configured"] is True
    assert first.data["dashboards"] == [{"id": 7, "title": "ورشة 🔧"}]
    assert set(first.data).isdisjoint({"embed_secret", "login_password", "password"})
    space.enabled_modules.remove("analytics")
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    refused = client.get(url)
    assert (refused.status_code, refused.data["code"], refused.data["module"]) == (
        404, "module_disabled", "analytics")
    assert AnalyticsConnection.objects.filter(pk=row.pk).values().get() == retained
    space.enabled_modules.append("analytics")
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    restored = client.get(url)
    assert (restored.status_code, restored.data) == (200, first.data)
    assert AnalyticsConnection.objects.filter(pk=row.pk).values().get() == retained
    assert AuditLog.objects.count() == before
    ddl.assert_not_called()
