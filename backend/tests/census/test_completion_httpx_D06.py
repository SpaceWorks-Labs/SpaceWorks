"""HTTPX sites retain their real validation, worker and checksum boundaries."""
from contextlib import contextmanager
from importlib import import_module
from ipaddress import ip_address
from types import SimpleNamespace as NS
from unittest.mock import Mock

import httpx
import pytest

from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import assert_no_secret, exact_error, invoke_failure
from tests.census.completion_http_faults_D06 import HttpFault
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_auth, pytest.mark.area_notifications, pytest.mark.area_membership]

OWNERS = {
    "apps/accounts/password_breach.py": ("breach_count",),
    "apps/accounts/turnstile.py": ("verify",),
    "apps/admin_api/import_sources_sheets.py": ("_pinned_stream",),
    "apps/analytics/grafana_client.py": ("fetch",),
    # 1290 sweep: the catalogue CSS request still uses HTTPX; backend/apps/card_designs/font_fetch.py:67
    "apps/card_designs/font_fetch.py": ("_css",),
    "apps/card_designs/segmentation.py": ("fetch_model",),
    "apps/card_designs/wallet/apple_push.py": ("notify",),
    "apps/card_designs/wallet/google.py": ("_access_token", "push_update"),
    "apps/integrations/push_apns.py": ("send_apns",),
}


@contextmanager
def _stream(response):
    try:
        yield response
    finally:
        response.close()


def _install(fault, method, *, client=False, success=None, streaming=False):
    selected = fault.httpx(method, client=client, success=success)
    if streaming:
        effect = selected.side_effect
        selected.side_effect = lambda *a, **kw: _stream(effect(*a, **kw))
    return selected


def _prepare(site, fault, monkeypatch, settings, tmp_path):
    module = import_module(site.module)
    expected, value = None, None
    method = site.callee.rsplit(".", 1)[-1]
    fault.wire = True
    client = "Client()" in site.callee
    success = None
    if site.owner == "breach_count":
        fault.wire = False
        value = 0 if fault.fault == "malformed" else None
        call = lambda: module.breach_count("census-password")
    elif site.owner == "verify":
        fault.wire = False
        settings.TURNSTILE_SECRET_KEY = "secret"
        request = NS(headers={"X-Turnstile-Token": "proof"}, content_type="application/json")
        # Only a real outage is "unavailable"; an answer that cannot be read refuses the token.
        value = "invalid" if fault.fault == "malformed" else "unavailable"
        call = lambda: module.verify(request, "login", "space.invalid", "203.0.113.1")
    elif site.owner == "_pinned_stream":
        # A deterministic public DNS answer still passes the real address checks.
        monkeypatch.setattr(module, "_getaddrinfo", lambda _: [(2, 1, 6, "", ("8.8.8.8", 443))])
        expected = module.SheetImportError
        call = lambda: module.fetch_sheet("https://docs.google.com/spreadsheets/d/" + "a" * 24,
                                          max_bytes=1024, max_rows=20)
    elif site.path.endswith("grafana_client.py"):
        monkeypatch.setattr(module, "_getaddrinfo", lambda *a: [(2, 1, 6, "", ("8.8.8.8", 443))])
        expected = None if fault.fault == "http_503" else module.GrafanaUnreachable
        call = lambda: module.fetch("https://provider.invalid", "/api/health", allow_private=False)
        value = (503, "", b"not-json")
    elif site.path.endswith("font_fetch.py"):
        from apps.card_designs.models import CardFont
        row = CardFont.objects.create(family="Census D06", weight=400)
        call = lambda: module.fetch_family(row.family)
        value = 0
    elif site.owner == "fetch_model":
        settings.CARD_PHOTO_MODEL_PATH = str(tmp_path / "model.onnx")
        expected = {"timeout": httpx.ReadTimeout, "connection": httpx.ConnectError,
                    "http_503": httpx.HTTPStatusError, "malformed": httpx.RemoteProtocolError}[fault.fault]
        call = module.fetch_model
    elif site.owner == "notify":
        monkeypatch.setattr(module, "apple_for", lambda _: NS(cert_pem=b"cert", key_pem=b"key", pass_type_id="pass.census"))
        device = NS(pk=7, push_token="token")
        pending = NS(filter=lambda **_: NS(order_by=lambda *_: [device]))
        row = NS(pk=11, makerspace_id=1, devices=pending)
        call, value = lambda: module.notify(row), module.PushResult(failed=[device.pk])
    elif site.path.endswith("google.py"):
        creds = NS(client_email="wallet@example.test", issuer_id="123", class_id="123.census")
        monkeypatch.setattr(module, "sign_jwt", lambda *a: "local-assertion")
        monkeypatch.setattr(module, "google_for", lambda _: creds)
        if site.owner == "_access_token":
            fault.wire = False
            import json
            expected = {"timeout": httpx.ReadTimeout, "connection": httpx.ConnectError,
                        "http_503": httpx.HTTPStatusError, "malformed": json.JSONDecodeError}[fault.fault]
            call = lambda: module._access_token(creds)
        else:
            monkeypatch.setattr(module, "_access_token", lambda _: "access-token")
            content = {"standing": "active", "issuer": "Space", "name": "Member", "number": "1",
                       "label": "Member", "label_value": "active", "valid_until": "", "qr": ""}
            row = NS(makerspace_id=1, serial="census", voided_at=None)
            if method == "post":
                monkeypatch.setattr(httpx, "patch", lambda *a, **kw: httpx.Response(404))
                success = lambda *a, **kw: httpx.Response(200)
            expected = None if fault.fault == "http_503" else {
                "timeout": httpx.ReadTimeout, "connection": httpx.ConnectError,
                "malformed": httpx.RemoteProtocolError}[fault.fault]
            # A failed class-creation attempt may recover through an accepted
            # object creation; that second response is authoritative.
            value = method == "post" and site.ordinal == 1 and fault.fault == "http_503"
            call = lambda: module.push_update(row, content)
    else:
        from apps.integrations.push_fcm import PushProviderError
        monkeypatch.setattr(module, "apns_authorization", lambda _: "local-assertion")
        expected = PushProviderError
        call = lambda: module.send_apns(NS(apns_topic="census"), "token", "production", "Title", "Body", {})
    _install(fault, method, client=client, success=success, streaming=method == "stream")
    return call, expected, value


def parameters():
    for site in sites_for("httpx_completion"):
        for fault in FAULTS:
            marks = pytest.mark.django_db if site.path.endswith("font_fetch.py") else ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_httpx_completion_keeps_failure_boundary(site, fault, monkeypatch, settings, tmp_path, caplog):
    injected = HttpFault(site, fault, monkeypatch)
    call, expected, value = _prepare(site, injected, monkeypatch, settings, tmp_path)
    result, error = invoke_failure(call, injected)
    if expected is not None:
        exact_error(error, expected)
        assert result is None
        if site.owner == "_pinned_stream":
            assert (error.status_code, error.code) == (502, "sheet_unreachable")
        if site.owner == "send_apns":
            assert error.invalid_token is False
        if site.path.endswith("grafana_client.py"):
            assert error.reason == ("timeout" if fault == "timeout" else "connection_failed")
    else:
        assert error is None
        assert result == value
        if site.path.endswith("font_fetch.py"):
            from apps.card_designs.models import CardFont
            assert list(CardFont.objects.filter(family="Census D06").values_list("state", "error", "font_key")) == [
                ("failed", "catalogue_unreachable", "")]
    if site.owner == "fetch_model":
        assert not (tmp_path / "model.onnx").exists()
    assert_no_secret(caplog.records)
