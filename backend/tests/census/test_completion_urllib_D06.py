"""Unbound urllib readers, template verification and private delivery probes."""
import http.client
import json
from importlib import import_module
from types import SimpleNamespace as NS
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import CompletionContractFailure, assert_no_secret, exact_error
from tests.census.faults_census_D06 import FAULTS, PRIVATE, Reply

pytestmark = [pytest.mark.area_events, pytest.mark.area_notifications, pytest.mark.area_platform]
OWNERS = {
    "apps/events/submissions/integrity_http.py": ("GitHubHttp.get_json",),
    "apps/integrations/messaging/templates_provider.py": ("validate_provider_template",),
    "apps/notifications/browser_alerts.py": ("_post",),
    "apps/storage_capabilities/delivery_probes.py": ("_http",),
    "apps/storage_capabilities/upload_probes.py": ("_request",),
}


def parameters():
    for site in sites_for("urllib_completion"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_urllib_completion_refuses_transport_failure(site, fault, monkeypatch, settings, caplog):
    module = import_module(site.module)
    wire = "storage_capabilities" in site.path or site.owner == "_post"
    reply = Reply(fault)
    effect = {"timeout": TimeoutError(PRIVATE), "connection": URLError(PRIVATE),
              "http_503": HTTPError("https://provider.invalid", 503, "Unavailable", {}, None),
              "malformed": http.client.BadStatusLine(PRIVATE) if wire else None}[fault]
    send = Mock(side_effect=effect, return_value=reply)
    if site.owner == "GitHubHttp.get_json":
        monkeypatch.setattr(module.urllib.request, "build_opener", Mock(return_value=Mock(open=send)))
        call = lambda: module.GitHubHttp().get_json("https://api.github.com/repos/example/project",
                    allowed_host="api.github.com", timeout_seconds=2, max_bytes=1024)
        expected = {"timeout": TimeoutError, "connection": URLError,
                    "http_503": HTTPError, "malformed": json.JSONDecodeError}[fault]
    elif site.owner == "validate_provider_template":
        settings.WHATSAPP_META_GRAPH_VERSION = "v23.0"
        monkeypatch.setattr(module, "urlopen", send)
        call = lambda: module.validate_provider_template(business_account_id="123", access_token="secret",
                    template_name="census", language="en", parameters=[])
        expected = module.TemplateCheckUnavailable
    elif site.owner == "_post":
        from apps.notifications import browser_alert_crypto as crypto
        monkeypatch.setattr(crypto, "encrypt", lambda *a: b"encrypted")
        monkeypatch.setattr(crypto, "vapid_headers", lambda *a: {})
        monkeypatch.setattr(module.urllib.request, "urlopen", send)
        settings.WEB_PUSH_VAPID_PRIVATE_KEY, settings.WEB_PUSH_VAPID_SUBJECT = "local-key", "mailto:test@example.test"
        subscription = NS(get_endpoint=lambda: "https://fcm.googleapis.com/fcm/send/census",
                          p256dh="public", get_auth_secret=lambda: "secret")
        call = lambda: module._post(subscription, b"{}")
        expected = None if fault == "http_503" else type(effect)
    else:
        from apps.storage_capabilities import CapabilityError
        monkeypatch.setattr(module, "urlopen", send)
        request = Request("https://provider.invalid/object")
        call = (lambda: module._http(request, 1024)) if site.owner == "_http" else (lambda: module._request(request))
        expected = None if fault == "http_503" else CapabilityError
    result, error = None, None
    try:
        result = call()
    except Exception as exc:
        error = exc
    send.assert_called_once()
    if expected is not None:
        exact_error(error, expected)
        if "storage_capabilities" in site.path:
            assert error.code == ("storage_delivery_probe_unknown" if site.owner == "_http" else "storage_upload_probe_unknown")
        if site.owner == "validate_provider_template":
            assert (error.status_code, str(error.detail["code"])) == (503, "template_check_unavailable")
    else:
        assert error is None
        assert (result[0] if site.owner == "_http" else result) == 503
    assert_no_secret(caplog.records)
