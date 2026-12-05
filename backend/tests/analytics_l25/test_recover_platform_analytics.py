"""RECOVER-PLATFORM (decision 1217): the platform analytics routes CITE-AUDIT sent back to UNCOVERED, over HTTP.

* telemetry (`admin-makerspace-telemetry`, `admin-platform-telemetry`): a refused PATCH (module off, invalid body) and
  the home control that saves;
* Grafana at platform scope (`admin-platform-grafana-connection|token|test`): live (configured) and closed (invalid
  values, no URL, an unreachable server), with every refusal changing and auditing nothing;
* the platform Metabase connection with and without a provisioned login (`admin-platform-analytics-connection`).
"""
import copy

import pytest
from django.urls import reverse

from apps.analytics import grafana_client, provisioning
from apps.analytics.models import AnalyticsConnection, PlatformAnalyticsConnection
from apps.audit.models import AuditLog
from apps.makerspaces.telemetry_defaults import defaults
from apps.makerspaces.telemetry_public import effective_telemetry

from .grafana_helpers import BOARDS, TOKEN, FakeGrafana, configure, g_platform_url
from .helpers import client_for, manager, space, superadmin

pytestmark = pytest.mark.django_db


def _audited(prefix):
    return AuditLog.objects.filter(action__startswith=prefix).count()


# ---------------------------------------------------------------- telemetry


def test_a_makerspace_telemetry_patch_is_refused_404_when_the_analytics_module_is_off_and_saves_when_on():
    off, on = space(analytics=False), space()
    config = defaults()
    config["pageview"] = {"provider": "ga4", "site_id": "G-ABC123", "endpoint": ""}
    for lab in (off, on):
        route = reverse("admin-makerspace-telemetry", kwargs={"makerspace_id": lab.pk})
        response = client_for(manager(lab)).patch(route, {"config": config}, format="json")
        assert response.status_code == (404 if lab is off else 200), lab.slug
    assert effective_telemetry(off) == defaults()
    assert effective_telemetry(on) == config


def test_the_platform_telemetry_patch_refuses_an_invalid_body_and_keeps_what_was_saved():
    root = client_for(superadmin())
    route = reverse("admin-platform-telemetry")
    config = defaults()
    config["pageview"] = {"provider": "ga4", "site_id": "G-PLAT1", "endpoint": ""}
    assert root.patch(route, {"config": config}, format="json").status_code == 200
    bad = copy.deepcopy(config)
    bad["pageview"]["endpoint"] = "https://evil.example/script.js?secret=x"
    response = root.patch(route, {"config": bad}, format="json")
    assert response.status_code == 400
    assert root.get(route).data["config"] == config
    assert client_for(manager(space())).patch(route, {"config": config}, format="json").status_code == 403


# ---------------------------------------------------------------- platform Grafana


@pytest.fixture
def grafana(monkeypatch):
    fake = FakeGrafana()
    monkeypatch.setattr(grafana_client, "fetch", fake)
    return fake


def test_the_platform_grafana_connection_is_saved_and_audited_by_field_name_only():
    root = client_for(superadmin())
    body = {"provider": "both", "grafana_url": "https://grafana.example.org/", "org_id": 2, "dashboards": BOARDS}
    response = root.patch(g_platform_url("-connection"), body, format="json")
    assert response.status_code == 200 and response.data["grafana_url"] == "https://grafana.example.org"
    entry = AuditLog.objects.get(makerspace__isnull=True, action="analytics.grafana_connection_updated")
    assert entry.meta["fields"] == ["dashboards", "grafana_url", "org_id", "provider"]
    assert "grafana.example.org" not in str(entry.meta)


@pytest.mark.parametrize("body", [
    {"grafana_url": "ftp://grafana.example.org"},
    {"grafana_url": "https://user:pw@grafana.example.org"},
    {"org_id": 0},
    {"provider": "looker"},
    {"dashboards": [{"uid": "a", "title": "x", "mode": "public", "public_token": ""}]},
])
def test_an_invalid_platform_grafana_connection_is_a_400_and_changes_nothing(body):
    root = client_for(superadmin())
    response = root.patch(g_platform_url("-connection"), body, format="json")
    assert response.status_code == 400
    row = PlatformAnalyticsConnection.load()
    assert row.grafana_url == "" and _audited("analytics.grafana_connection_updated") == 0


def test_the_platform_token_is_saved_encrypted_and_revoked_once_and_a_second_revoke_is_typed():
    root = client_for(superadmin())
    saved = root.post(g_platform_url("-token"), {"token": TOKEN}, format="json")
    assert saved.status_code == 200 and saved.data["token_set"] is True and TOKEN not in str(saved.data)
    row = PlatformAnalyticsConnection.load()
    assert row.grafana_token.startswith("fernet:") and row.get_grafana_token() == TOKEN
    assert root.delete(g_platform_url("-token")).status_code == 204
    assert PlatformAnalyticsConnection.load().grafana_token == ""
    assert _audited("analytics.grafana_token_revoked") == 1
    again = root.delete(g_platform_url("-token"))
    assert again.data["code"] == "grafana_token_missing" and _audited("analytics.grafana_token_revoked") == 1


@pytest.mark.parametrize("token", ["short", "has space inside token", "x" * 600])
def test_an_invalid_platform_token_is_a_400_and_stores_nothing(token):
    response = client_for(superadmin()).post(g_platform_url("-token"), {"token": token}, format="json")
    assert response.status_code == 400
    assert PlatformAnalyticsConnection.load().grafana_token == "" and _audited("analytics.grafana_token_") == 0


def test_the_platform_connection_test_reports_a_working_one_and_a_typed_refusal_without_a_url(grafana):
    root = client_for(superadmin())
    assert root.post(g_platform_url("-test")).status_code == 409
    assert grafana.calls == []
    configure(None)
    response = root.post(g_platform_url("-test"))
    assert response.status_code == 200 and response.data["ok"] is True and response.data["dashboards_found"] == 2
    assert [check["name"] for check in response.data["checks"]] == ["health", "search"]
    assert AuditLog.objects.get(makerspace__isnull=True, action="analytics.grafana_connection_tested").meta == {
        "scope": "platform", "ok": True}


def test_an_unreachable_platform_grafana_is_a_typed_result_not_an_error(monkeypatch):
    monkeypatch.setattr(grafana_client, "fetch", FakeGrafana(error="timeout"))
    configure(None)
    response = client_for(superadmin()).post(g_platform_url("-test"))
    assert response.status_code == 200 and response.data["ok"] is False
    assert [check["name"] for check in response.data["checks"]] == ["health"]


# ---------------------------------------------------------------- platform Metabase connection, with and without a login


@pytest.fixture
def ddl(monkeypatch):
    calls = []
    monkeypatch.setattr(provisioning, "ensure_login", lambda role, password, makerspace_id, using="default": calls.append(role))
    monkeypatch.setattr(provisioning, "drop_login", lambda role, using="default": calls.append(role))
    monkeypatch.setattr(provisioning, "availability", lambda: (True, ""))
    return calls


def test_the_platform_metabase_connection_patch_validates_with_and_without_a_login_and_never_touches_the_login(ddl):
    root = client_for(superadmin())
    route = reverse("admin-platform-analytics-connection")
    login = reverse("admin-platform-analytics-login")
    assert PlatformAnalyticsConnection.load().login_role == ""  # state: no login
    assert root.patch(route, {"embed_secret": "short"}, format="json").status_code == 400
    ok = root.patch(route, {"metabase_url": "https://metabase.example.org", "embed_secret": "s" * 40}, format="json")
    assert ok.status_code == 200 and ok.data["embed_secret_set"] is True and "s" * 40 not in str(ok.data)
    assert ddl == []
    created = root.post(login, {"confirm": True}, format="json")
    assert created.status_code == 201 and len(ddl) == 1
    role = PlatformAnalyticsConnection.load().login_role  # state: a login exists
    assert role == ddl[0]
    assert root.patch(route, {"metabase_url": "javascript:alert(1)"}, format="json").status_code == 400
    again = root.patch(route, {"metabase_url": "https://metabase2.example.org"}, format="json")
    assert again.status_code == 200
    row = PlatformAnalyticsConnection.load()
    assert row.login_role == role and row.metabase_url == "https://metabase2.example.org" and ddl == [role]
    assert not AnalyticsConnection.objects.exclude(metabase_url="").exists()
