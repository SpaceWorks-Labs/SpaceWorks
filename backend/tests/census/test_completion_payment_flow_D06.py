"""Real checkout coordination rolls back provider claiming and retains the debt."""
import logging

import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.payments.checkout_coordination import _create_checkout_safely
from apps.payments.models import ManualSettlement, Payment, Refund
from apps.payments.providers import razorpay
from tests.census.adapters.d06_runtime import module_seed
from tests.census.cases_census_D06 import sites_for
from tests.census.faults_census_D06 import FAULTS, urllib_fault
from tests.census.test_stripe_census_D06 import sdk_for
from tests.payments.ledger_fixtures_cx11b_g5 import seed

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments]


@pytest.fixture(scope="module")
def checkout_context(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), module_seed():
        context = seed(False)
        yield context


def _snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (Payment, Refund, ManualSettlement, AuditLog)}


@pytest.mark.parametrize("family", ("stripe_checkout", "razorpay"))
@pytest.mark.parametrize("fault", FAULTS)
def test_checkout_worker_preserves_unclaimed_debt_and_audit(
        family, fault, checkout_context, monkeypatch, caplog):
    context = checkout_context
    rail = context.rail
    rail.refresh_from_db()
    rail.provider = "stripe" if family == "stripe_checkout" else "razorpay"
    rail.stripe_publishable_key = "pk_census"
    rail.set_stripe_secret_key("sk_census")
    rail.set_stripe_webhook_secret("whsec_census")
    rail.razorpay_key_id = "rzp_census"
    rail.set_razorpay_key_secret("private")
    rail.set_razorpay_webhook_secret("private")
    rail.save()
    before = _snapshot()
    if family == "stripe_checkout":
        selected = sdk_for(monkeypatch, sites_for(family)[0], fault)
    else:
        selected, _reply = urllib_fault(monkeypatch, razorpay.urllib.request, fault)
    caplog.set_level(logging.ERROR)
    assert _create_checkout_safely(context.payment.pk, actor=context.actor) is None
    selected.assert_called_once()
    assert _snapshot() == before
    assert [(record.getMessage(), record.__dict__.get("payment_id")) for record in caplog.records
            if record.name == "apps.payments.checkout_coordination"] == [
                ("payment_checkout_creation_failed", context.payment.pk)]
    context.payment.refresh_from_db()
    assert (context.payment.provider, context.payment.online_rail, context.payment.status) == ("unclaimed", None, "pending")
