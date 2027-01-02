"""Decisions 2474 and 2478: a dashboard may chart the ledger or prizes, and a database login reads the same views, so both
are handed out in a browser session only."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.analytics import grafana_live, services
from apps.analytics.api import AnalyticsEmbedView, AnalyticsLoginRotateView, AnalyticsLoginView, platform
from apps.analytics.grafana_api import GrafanaEmbedView, GrafanaRenderView
from apps.analytics.grafana_api import platform as grafana_platform
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from tests.api_r2.session_clients import staff_client

from .grafana_helpers import configure, g_space_url
from .helpers import client_for, manager, platform_url, space, space_url, superadmin

pytestmark = pytest.mark.django_db(transaction=True)
REFUSED = (403, "full_session_required")


@pytest.fixture
def opened(monkeypatch):
    calls = []
    for module, name in ((services, "embed"), (grafana_live, "embed"), (grafana_live, "render")):
        monkeypatch.setattr(module, name, lambda *args, **kwargs: calls.append(args) or b"")
    return calls


@pytest.mark.parametrize("kind", ["phone", "pat", "oauth"])
def test_a_phone_and_a_token_open_no_dashboard(monkeypatch, opened, kind):
    makerspace = space()
    configure(makerspace)
    boss = manager(makerspace)
    client = staff_client(kind, boss, makerspace, monkeypatch)
    for url in (space_url("-embed", makerspace, 4), g_space_url("-embed", makerspace, "sw-inv"),
                g_space_url("-render", makerspace, "sw-mach")):
        answer = client.get(url)
        assert answer.status_code == 403, (url, answer.data)
        if kind == "phone":
            assert answer.data["code"] == "full_session_required" and "browser" in str(answer.data["detail"])
    assert opened == [] and not AuditLog.objects.filter(action__endswith="dashboard_viewed").exists()


@pytest.mark.parametrize("view, kwargs", [
    (AnalyticsEmbedView, {"dashboard_id": 4}), (GrafanaEmbedView, {"uid": "sw-inv"}), (GrafanaRenderView, {"uid": "sw-mach"})])
@pytest.mark.parametrize("of_platform", [False, True])
def test_every_variant_asks(opened, view, kwargs, of_platform):
    if of_platform:
        view = (platform if view is AnalyticsEmbedView else grafana_platform)(view)
        person = superadmin()
    else:
        makerspace = space()
        person, kwargs = manager(makerspace), {**kwargs, "makerspace_id": makerspace.pk}
    request = APIRequestFactory().get("/")
    force_authenticate(request, person)
    request.api_client = ApiClient(client_id="dashboards", label="Dashboards")
    answer = view.as_view()(request, **kwargs)
    assert (answer.status_code, answer.data["code"]) == REFUSED and opened == []


def test_the_browser_still_opens_them(opened):
    makerspace = space()
    configure(makerspace)
    answer = client_for(manager(makerspace)).get(g_space_url("-render", makerspace, "sw-mach"))
    assert answer.status_code == 200 and len(opened) == 1


@pytest.fixture
def handed_out(monkeypatch):
    calls = []
    for name in ("create_login", "rotate_login"):
        monkeypatch.setattr(services, name, lambda *args, **kwargs: calls.append(args) or {
            "host": "db", "port": 5432, "database": "spaceworks", "schema": "analytics", "role": "reader", "password": "shown-once"})
    monkeypatch.setattr(services, "revoke_login", lambda *args, **kwargs: None)
    return calls


@pytest.mark.parametrize("kind", ["phone", "pat", "oauth"])
def test_a_phone_and_a_token_get_no_database_login(monkeypatch, handed_out, kind):
    makerspace = space()
    client = staff_client(kind, manager(makerspace), makerspace, monkeypatch)
    for url, body in ((space_url("-login", makerspace), {"confirm": True}), (space_url("-login-rotate", makerspace), {})):
        answer = client.post(url, body, format="json")
        assert answer.status_code == 403 and "shown-once" not in str(answer.data), (url, answer.data)
        if kind == "phone":
            assert answer.data["code"] == "full_session_required" and "browser" in str(answer.data["detail"])
    assert handed_out == []


@pytest.mark.parametrize("view", [AnalyticsLoginView, AnalyticsLoginRotateView])
@pytest.mark.parametrize("of_platform", [False, True])
def test_every_login_refuses_an_app_connection(handed_out, view, of_platform):
    if of_platform:
        view, person, kwargs = platform(view), superadmin(), {}
    else:
        makerspace = space()
        person, kwargs = manager(makerspace), {"makerspace_id": makerspace.pk}
    request = APIRequestFactory().post("/", {"confirm": True}, format="json")
    force_authenticate(request, person)
    request.api_client = ApiClient(client_id="reader", label="Reader")
    answer = view.as_view()(request, **kwargs)
    assert (answer.status_code, answer.data["code"]) == REFUSED and handed_out == []


def test_the_browser_still_confirms_the_identity(handed_out):
    makerspace = space()
    for client, urls in (
            (client_for(manager(makerspace)), (space_url("-login", makerspace), space_url("-login-rotate", makerspace))),
            (client_for(superadmin()), (platform_url("-login"), platform_url("-login-rotate")))):
        ReauthenticationSession.objects.update(auth_time=timezone.now() - timedelta(days=1))
        for url in urls:
            answer = client.post(url, {"confirm": True}, format="json")
            assert (answer.status_code, answer.data["code"]) == (403, "recent_reauth_required"), (url, answer.data)
    assert handed_out == []


def test_the_browser_gets_the_login_and_a_phone_may_still_revoke_it(monkeypatch, handed_out):
    makerspace = space()
    boss = manager(makerspace)
    created = client_for(boss).post(space_url("-login", makerspace), {"confirm": True}, format="json")
    assert created.status_code == 201 and created.data["password"] == "shown-once" and len(handed_out) == 1
    revoked = staff_client("phone", boss, makerspace, monkeypatch).delete(space_url("-login", makerspace))
    assert (revoked.status_code, getattr(revoked, "data", None) and revoked.data.get("code")) in (
        (204, None), (403, "recent_reauth_required"))
