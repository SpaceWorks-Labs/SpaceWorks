"""Actual native API + transactions + ledger/audit snapshots on SDK failure."""
import logging

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.payments.models import Payment, Refund, ManualSettlement
from tests.payments.ledger_fixtures_cx11b_g5 import seed
from tests.census.cases_census_D06 import sites_for
from tests.census.faults_census_D06 import FAULTS
from tests.census.test_stripe_census_D06 import sdk_for

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments, pytest.mark.area_mobile]


@pytest.fixture
def native_context(db):
    # Inside the test's own transaction, so the request's locks are not judged with the seed's.
    context = seed(True)
    rail = context.rail
    rail.provider, rail.stripe_publishable_key = "stripe", "pk_census"
    rail.set_stripe_secret_key("sk_census")
    rail.set_stripe_webhook_secret("whsec_census")
    rail.save()
    return context


def _snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (Payment, Refund, ManualSettlement, AuditLog)}


ERROR_CLASSES = {"timeout": "APIConnectionError", "connection": "APIConnectionError",
                 "http_503": "APIError", "malformed": "PaymentsUnavailable"}


class NativeDiagnosticFailure(AssertionError):
    pass


@pytest.mark.parametrize("site", sites_for("stripe_native"), ids=lambda s: s.key)
@pytest.mark.parametrize("fault", FAULTS)
def test_native_intent_failure_is_503_and_rolls_back(site, fault, native_context, monkeypatch):
    context = native_context
    if site.owner == "retrieve_payment_intent":
        Payment.objects.filter(pk=context.payment.pk).update(
            provider="stripe", stripe_provider="raw", online_rail="native_payment_intent",
            stripe_payment_intent_id="pi_census")
    before = _snapshot()
    selected = sdk_for(monkeypatch, site, fault)
    url = reverse("member-payment-mobile-intent", kwargs={
        "makerspace_id": context.space.pk, "payment_id": context.payment.pk})
    response = context.payer_client.post(url, {}, format="json")
    selected.assert_called_once()
    assert (response.status_code, response.data) == (503, {
        "detail": "Payments are temporarily unavailable.", "code": "payments_unavailable"})
    assert _snapshot() == before


@pytest.mark.parametrize("site", sites_for("stripe_native"), ids=lambda s: s.key)
@pytest.mark.parametrize("fault", FAULTS)
def test_native_intent_failure_has_structured_diagnostic(
        site, fault, native_context, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    context = native_context
    if site.owner == "retrieve_payment_intent":
        Payment.objects.filter(pk=context.payment.pk).update(
            provider="stripe", stripe_provider="raw", online_rail="native_payment_intent",
            stripe_payment_intent_id="pi_census")
    selected = sdk_for(monkeypatch, site, fault)
    url = reverse("member-payment-mobile-intent", kwargs={
        "makerspace_id": context.space.pk, "payment_id": context.payment.pk})
    response = context.payer_client.post(url, {}, format="json")
    selected.assert_called_once()
    assert (response.status_code, response.data["code"]) == (503, "payments_unavailable")
    logs = [(r.__dict__.get("payment_id"), r.__dict__.get("error_class"), r.__dict__.get("error_code"))
            for r in caplog.records if r.name == "apps.payments_rail.views_member_mobile"]
    # Decision 2211: our id, the failing class and the provider's own code; these faults carry none.
    if logs != [(context.payment.pk, ERROR_CLASSES[fault], "")]:
        raise NativeDiagnosticFailure(f"Expected payment availability log, got {logs!r}")
