"""Decision 2274: without a webhook secret nothing is offered online, so every surface uses the desk."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from apps.managed_hosting.serializers import HostingInvoiceSerializer
from apps.payments import availability, resolution
from apps.payments.models_settings import MakerspacePaymentSettings, PlatformStripeConnectSettings
from apps.shop import gates

KEYS = {"stripe": {"stripe_secret_key": "sk", "stripe_webhook_secret": "wh"},
        "razorpay": {"razorpay_key_id": "id", "razorpay_key_secret": "s", "razorpay_webhook_secret": "wh"}}


def _merchant(provider, secret):
    values = dict(KEYS[provider], provider=provider)
    values[f"{provider}_webhook_secret"] = secret
    return MakerspacePaymentSettings(**values)


@pytest.mark.parametrize("secret", ["", "wh"])
@pytest.mark.parametrize("provider", ["stripe", "razorpay"])
def test_the_shared_rule_needs_the_webhook_secret(monkeypatch, provider, secret):
    monkeypatch.setattr(MakerspacePaymentSettings, "for_makerspace", lambda _space: _merchant(provider, secret))
    monkeypatch.setattr(resolution, "hosts_other_spaces", lambda: False)
    monkeypatch.setattr(availability, "module_enabled", lambda *_: True)
    monkeypatch.setattr(availability, "feature_enabled", lambda *_: True)
    assert gates.online_rail(object()) is bool(secret)


def test_a_connected_account_needs_the_platform_webhook_secret(monkeypatch):
    merchant = MakerspacePaymentSettings(connect_account_id="acct", connect_charges_enabled=True,
                                         connect_status=MakerspacePaymentSettings.ConnectStatus.ACTIVE)
    monkeypatch.setattr(MakerspacePaymentSettings, "for_makerspace", lambda _space: merchant)
    monkeypatch.setattr(resolution, "hosts_other_spaces", lambda: True)
    monkeypatch.setattr(PlatformStripeConnectSettings, "load", lambda: PlatformStripeConnectSettings(
        stripe_secret_key="sk", stripe_connect_client_id="ca"))
    assert resolution.resolve_payment_source(object()) is None


@pytest.mark.parametrize("secret", ["", "wh"])
@pytest.mark.parametrize("provider", ["stripe", "razorpay"])
def test_a_hosting_invoice_is_payable_online_only_with_the_secret(monkeypatch, provider, secret):
    row = PlatformHostingBillingSettings(provider=provider, **KEYS[provider])
    setattr(row, f"{provider}_webhook_secret", secret)
    load = Mock(return_value=row)
    monkeypatch.setattr(PlatformHostingBillingSettings, "current", load)
    monkeypatch.setattr("apps.managed_hosting.serializers.online_billing_enabled", lambda: True)
    serializer = HostingInvoiceSerializer()
    invoice = SimpleNamespace(status=HostingInvoice.Status.OPEN)
    assert [serializer.get_online_payable(invoice) for _ in range(2)] == [bool(secret)] * 2
    assert load.call_count == 1
