"""The shared transport and all three previously unbound pinned callers."""
import socket
from importlib import import_module
from types import SimpleNamespace as NS

import pytest

from apps import outbound_http, outbound_policy
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import assert_no_secret, exact_error
from tests.census.completion_http_faults_D06 import pinned_connection
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_devices, pytest.mark.area_presence, pytest.mark.area_membership]
OWNERS = {
    "apps/outbound_http.py": ("_exchange",),
    "apps/card_designs/image_adapter/client.py": ("_exchange",),
    "apps/devices/services_adapter_webhook.py": ("_post",),
    "apps/presence/anthias_client.py": ("AnthiasClient._request",),
}


@pytest.mark.parametrize("site", sites_for("pinned_completion"), ids=lambda site: site.key)
@pytest.mark.parametrize("fault", FAULTS)
def test_pinned_failure_reaches_real_exchange(site, fault, monkeypatch, caplog):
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
    if expected is None:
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
