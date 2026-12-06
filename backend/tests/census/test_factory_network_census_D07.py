"""The real Mattermost input validator runs against deterministic factory DNS."""
import socket
from unittest.mock import Mock

import pytest
from django.urls import resolve, reverse

from apps.accounts.models import User
from apps.makerspaces.models import Makerspace
from tests.census.adapters import d07_factory
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, World
from tests.census.inventory_census_D07 import Operation

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy, pytest.mark.area_mattermost]


def installation():
    space = Makerspace.objects.create(name="Census network", slug="census-network")  # 1290 sweep: factory setup persists channel configuration with a tenant FK; backend/apps/integrations/models_endpoints.py:13
    world = World(space=space, actor=User(pk=11), clients={"browser": object()})
    path = reverse("notification-mattermost-install", kwargs={"makerspace_id": space.pk})
    match = resolve(path)
    operation = Operation(path, match.view_name, "POST", match.func)
    values = {"server_url": "https://mattermost.census.example", "bot_token": "bot-token",
              "client_id": "a" * 26, "client_secret": "client-secret", "webhook_token": "webhook-secret"}
    return operation, world, values


def test_census_blocks_unstubbed_dns_immediately(census_no_real_dns):
    with pytest.raises(AssertionError) as caught:
        socket.getaddrinfo("unstubbed.census.invalid", 443, type=socket.SOCK_STREAM)
    assert str(caught.value) == (
        "Census real DNS is blocked: unstubbed.census.invalid:443; "
        "stub resolution at the census factory boundary."
    )
    census_no_real_dns.assert_called_once_with("unstubbed.census.invalid", 443, type=socket.SOCK_STREAM)
    census_no_real_dns.reset_mock()


@pytest.mark.django_db  # 1290 sweep: installation setup now reads the real tenant source gate; backend/apps/tenant_migration/gate_runtime.py:49
def test_factory_validates_real_installation_input_without_dns(monkeypatch, census_no_real_dns):
    operation, world, values = installation()
    resolver = Mock(wraps=d07_factory.public_dns)
    monkeypatch.setattr(d07_factory, "public_dns", resolver)
    command = d07_factory.prepare(operation, world, values=values)
    assert command.body == values
    assert command.serializer.validated_data == values
    assert command.input_kind == "fields"
    resolver.assert_called_once_with("mattermost.census.example", 443, type=socket.SOCK_STREAM)
    assert socket.getaddrinfo is census_no_real_dns
    census_no_real_dns.assert_not_called()


def test_factory_resolver_preserves_the_port_and_returns_a_public_address():
    assert d07_factory.public_dns("mattermost.census.example", 8443, type=socket.SOCK_STREAM) == [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 8443))
    ]


@pytest.mark.django_db  # 1290 sweep: installation setup reads the source gate before URL validation; backend/apps/tenant_migration/gate_runtime.py:49
def test_factory_keeps_url_validation_and_restores_dns_on_failure(census_no_real_dns):
    operation, world, values = installation()
    values["server_url"] = "http://mattermost.census.example"
    with pytest.raises(UnsupportedAdapter) as caught:
        d07_factory.prepare(operation, world, values=values)
    assert caught.value.__cause__.get_codes() == {"server_url": {"server_url": "invalid"}}
    assert socket.getaddrinfo is census_no_real_dns
    census_no_real_dns.assert_not_called()
