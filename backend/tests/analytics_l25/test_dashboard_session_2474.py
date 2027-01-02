"""Decision 2474: a dashboard may chart the ledger or prizes, so each one opens in a browser session only."""
import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.analytics import grafana_live, services
from apps.analytics.api import AnalyticsEmbedView, platform
from apps.analytics.grafana_api import GrafanaEmbedView, GrafanaRenderView
from apps.analytics.grafana_api import platform as grafana_platform
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from tests.api_r2.session_clients import staff_client

from .grafana_helpers import configure, g_space_url
from .helpers import client_for, manager, space, space_url, superadmin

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
