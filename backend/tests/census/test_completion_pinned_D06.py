"""Failures at the shared pinned transport and its callers."""
import socket
from importlib import import_module
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from apps import outbound_http, outbound_policy
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import assert_no_secret, exact_error
from tests.census.completion_http_faults_D06 import pinned_connection
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_devices, pytest.mark.area_presence, pytest.mark.area_membership]
FONT_FETCH = "apps/card_designs/font_fetch.py"
OWNERS = {
    "apps/outbound_http.py": ("_exchange",),
    "apps/card_designs/image_adapter/client.py": ("_exchange",),
    # 1290 sweep: exercise font downloads through the pinned transport; backend/apps/card_designs/font_fetch.py:78,112
    FONT_FETCH: ("_download",),
    "apps/devices/services_adapter_webhook.py": ("_post",),
    "apps/presence/anthias_client.py": ("AnthiasClient._request",),
}


def parameters():
    for site in sites_for("pinned_completion"):
        is_font = site.path == FONT_FETCH
        marks = pytest.mark.django_db if is_font else ()
        for fault in FAULTS:
            yield pytest.param(site, fault, id=f"{fault}-{site.key}", marks=marks)
        if is_font:
            # 1290 sweep: exercise the byte limit through the pinned reader; backend/apps/card_designs/font_fetch.py:78-82
            yield pytest.param(site, "too_large", id=f"too_large-{site.key}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_pinned_failure_reaches_real_exchange(site, fault, monkeypatch, caplog, settings):
    def resolve(host, port, *args, **kwargs):
        # Anthias also resolves the server hostname to exclude its own addresses.
        address = "8.8.8.8" if host == "provider.invalid" else "127.0.0.1"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0))]
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    from apps.presence import anthias_networks
    anthias_networks.reset_cache()
    connection = pinned_connection(monkeypatch, fault)
    module = import_module(site.module)
    expected = None
    if site.path == "apps/outbound_http.py":
        target = outbound_policy.resolve("https://provider.invalid")
        call = lambda: module.send(target, "POST", max_bytes=1024)
        expected = None if fault == "http_503" else module.OutboundError
    elif site.path == FONT_FETCH:
        from apps.card_designs import storage
        from apps.card_designs.models import CardFont

        settings.CARD_FONT_DOWNLOADS_ENABLED = True
        row = CardFont.objects.create(family="Census D06", weight=400)
        monkeypatch.setattr(module, "_css", lambda family, weights: {400: "https://provider.invalid/font.ttf"})
        if fault == "too_large":
            monkeypatch.setattr(module, "MAX_FONT_BYTES", 1)
        put_bytes = Mock()
        monkeypatch.setattr(storage, "put_bytes", put_bytes)
        call = lambda: module.fetch_family(row.family)
    elif "image_adapter" in site.path:
        config = module.ProviderConfig("https://provider.invalid", "secret", "space")
        call = lambda: module.test_connection(config)
        expected = module.AdapterError
    elif "anthias_client" in site.path:
        player = NS(host_url="https://provider.invalid", username="", get_password=lambda: "", api_version="v2")
        call = module.AnthiasClient(player).detect
        expected = module.AnthiasError
    else:
        call = lambda: module._post("https://provider.invalid/webhook", b"{}", {})
        expected = None if fault == "http_503" else outbound_http.OutboundError
    result, error = None, None
    try:
        result = call()
    except Exception as exc:
        error = exc
    connection.request.assert_called_once()
    connection.close.assert_called_once()
    if site.path == FONT_FETCH:
        # 1290 sweep: pin the failed worker state and empty artifact metadata; backend/apps/card_designs/font_fetch.py:114-120
        assert connection.request.call_args.args == ("GET", "/font.ttf")
        assert error is None
        assert result == 0
        row.refresh_from_db()
        expected_code = "font_too_large" if fault == "too_large" else "download_failed"
        assert (row.state, row.error, row.font_key, row.sha256, row.size_bytes, row.fetched_at) == (
            "failed", expected_code, "", "", 0, None,
        )
        put_bytes.assert_not_called()
    elif expected is None:
        assert error is None
        assert (result.status if site.path == "apps/outbound_http.py" else result) == 503
    else:
        exact_error(error, expected)
        assert result is None
        if "image_adapter" in site.path:
            assert error.code == {"timeout": "provider_timeout", "connection": "provider_unreachable",
                                  "http_503": "unavailable", "malformed": "provider_unreachable"}[fault]
        else:
            assert error.reason == {"timeout": "timeout", "connection": "unreachable",
                                    "http_503": "http_error", "malformed": "unreachable"}[fault]
    assert_no_secret(caplog.records)
