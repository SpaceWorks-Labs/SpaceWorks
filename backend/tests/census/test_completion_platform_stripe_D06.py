"""Platform Stripe transport faults and a real hosting-invoice checkout refusal."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
import stripe
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments import connect
from apps.payments.models import MakerspacePaymentSettings, PlatformStripeConnectSettings
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import CompletionContractFailure, exact_error
from tests.census.faults_census_D06 import FAULTS, assert_sanitized
from tests.census.test_completion_account_flow_D06 import account_world  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments, pytest.mark.area_platform]
OWNERS = {
    "apps/payments/connect.py": ("exchange_oauth_code", "deauthorize_account", "fetch_account"),
    "apps/managed_hosting/online.py": ("_stripe_session", "_stripe_close"),
    "apps/managed_hosting/online_lookup.py": ("_stripe_page",),
}


def _sdk_fault(selected, fault, *, status_only=False):
    if fault == "malformed" and not status_only:
        selected.return_value = {}
    elif fault == "http_503" or fault == "malformed":
        selected.side_effect = stripe.APIError("Unavailable", http_status=503 if fault == "http_503" else 200)
    else:
        selected.side_effect = stripe.APIConnectionError("Census " + fault)


def _platform_sdk(monkeypatch):
    row = PlatformStripeConnectSettings.load()
    row.stripe_connect_client_id = "ca_census"
    row.set_stripe_secret_key("sk_census")
    row.set_stripe_webhook_secret("whsec_census")
    row.save()
    sdk = Mock()
    monkeypatch.setattr(stripe, "StripeClient", Mock(return_value=sdk))
    return sdk


def parameters():
    for site in sites_for("platform_stripe_completion"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_platform_stripe_refuses_failed_exchange(site, fault, monkeypatch, account_world, settings, caplog):
    if site.owner == "_stripe_session":
        from apps.managed_hosting import online
        from apps.managed_hosting.models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings
        settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
        settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
        configuration = PlatformHostingBillingSettings.load()
        configuration.provider = "stripe"
        configuration.set_secret("stripe_secret_key", "sk_census")
        configuration.set_secret("stripe_webhook_secret", "whsec_census")  # no page opens without it (2274)
        configuration.save()
        invoice = HostingInvoice.objects.create(number="CENSUS-D06", makerspace=account_world.space,
            makerspace_id_snapshot=account_world.space.pk, makerspace_name=account_world.space.name,
            description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate())
        selected = Mock()
        monkeypatch.setattr(stripe.checkout.Session, "create", selected)
        _sdk_fault(selected, fault)
        models = (HostingInvoice, HostingInvoiceReceipt, AuditLog)
        before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
        result, error = None, None
        try:
            result = online.start_checkout(account_world.space.pk, invoice.pk, actor=account_world.actor)
        except Exception as exc:
            error = exc
        selected.assert_called_once()
        exact_error(error, online.ProviderUnavailable)
        assert (error.status_code, error.detail["code"]) == (409, "online_billing_unavailable")
        assert result is None
        assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
        assert [(r.getMessage(), r.__dict__.get("provider")) for r in caplog.records
                if r.name == online.__name__] == [("hosting_checkout_failed", "stripe")]
    elif site.owner in {"_stripe_page", "_stripe_close"}:
        # Decision 1119: the reuse probe refuses on an unreachable provider; the superseded-session close is best-effort and only logs.
        from apps.managed_hosting import online
        from apps.managed_hosting.models import HostingInvoice, HostingInvoiceReceipt
        selected = Mock()
        monkeypatch.setattr(stripe.checkout.Session, "retrieve" if site.owner == "_stripe_page" else "expire", selected)
        _sdk_fault(selected, fault, status_only=site.owner == "_stripe_close")
        row = NS(secret=lambda _: "sk_census")
        invoice = NS(pk=1, currency="INR", amount_minor=100, number="INV-1")
        models = (HostingInvoice, HostingInvoiceReceipt, AuditLog)
        before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
        result, error = None, None
        try:
            result = (online._live(row, "stripe", "cs_census", invoice) if site.owner == "_stripe_page"
                      else online._stripe_close(row, "cs_census"))
        except Exception as exc:
            error = exc
        selected.assert_called_once()
        if site.owner == "_stripe_page":
            assert result is None
            exact_error(error, online.ProviderUnavailable)
            assert (error.status_code, error.detail["code"]) == (409, "online_billing_unavailable")
        else:
            assert result is False and error is None
        assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
        logged = "hosting_checkout_failed" if site.owner == "_stripe_page" else "hosting_checkout_close_failed"
        assert [(r.getMessage(), r.__dict__.get("provider")) for r in caplog.records
                if r.name == online.__name__] == [(logged, "stripe")]
    else:
        sdk = _platform_sdk(monkeypatch)
        selected = {"exchange_oauth_code": sdk.oauth.token, "deauthorize_account": sdk.oauth.deauthorize,
                    "fetch_account": sdk.v1.accounts.retrieve}[site.owner]
        _sdk_fault(selected, fault, status_only=site.owner == "deauthorize_account")
        models = (MakerspacePaymentSettings, AuditLog)
        before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
        result, error = None, None
        try:
            result = getattr(connect, site.owner)("acct_census" if site.owner != "exchange_oauth_code" else "code")
        except Exception as exc:
            error = exc
        selected.assert_called_once()
        if site.owner == "fetch_account" and fault == "malformed":
            # The consumer derives a denied status from absent capability flags.
            assert (result, error) == ({}, None)
        else:
            expected = (connect.PaymentsUnavailable if site.owner == "fetch_account" or fault == "malformed"
                        and site.owner == "exchange_oauth_code" else
                        stripe.APIError if fault in {"http_503", "malformed"} else stripe.APIConnectionError)
            exact_error(error, expected)
        assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    assert_sanitized(caplog.records)
