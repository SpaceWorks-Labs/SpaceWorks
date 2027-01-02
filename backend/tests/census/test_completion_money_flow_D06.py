"""Staff refund/waiver decisions and provider polling preserve money traceability."""
import logging

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment, Refund
from tests.census.cases_census_D06 import sites_for
from tests.census.faults_census_D06 import FAULTS, assert_sanitized
from tests.census.test_completion_payment_flow_D06 import checkout_context  # noqa: F401
from tests.census.test_stripe_census_D06 import sdk_for

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments, pytest.mark.area_payments_ledger]


def _stripe_rail(context):
    rail = context.rail
    rail.refresh_from_db()
    rail.provider, rail.stripe_publishable_key = "stripe", "pk_census"
    rail.set_stripe_secret_key("sk_census")
    rail.set_stripe_webhook_secret("whsec_census")
    rail.save()


def _payment(context, *, native=False, paid=False):
    _stripe_rail(context)
    original = context.payment
    # Reuse the one charge for this subject: a second row violates the ledger
    # uniqueness rule before the provider boundary can be exercised.
    Payment.objects.filter(pk=original.pk).update(provider="stripe", stripe_provider="raw",
        online_rail="native_payment_intent" if native else "checkout",
        stripe_payment_intent_id="pi_completion" if native or paid else None,
        stripe_checkout_session_id=None if native else "cs_completion")
    row = Payment.objects.get(pk=original.pk)
    if paid:
        Payment.objects.filter(pk=row.pk).update(status="paid_online")
        row.refresh_from_db()
    return row


@pytest.mark.parametrize("fault", FAULTS)
def test_refund_approval_keeps_unknown_outcome_reserved(
        fault, checkout_context, monkeypatch, caplog, django_capture_on_commit_callbacks):
    from apps.payments.services_refund_cases import open_due_case
    from apps.payments.services_refund_decisions import approve_case
    payment = _payment(checkout_context, paid=True)
    case = open_due_case(payment, reason_code="staff_cancelled", actor=checkout_context.actor)
    assert case is not None
    before = Payment.objects.filter(pk=payment.pk).values().get()
    receipts = list(ManualSettlement.objects.order_by("pk").values())
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    selected = sdk_for(monkeypatch, sites_for("stripe_refund")[0], fault)
    caplog.set_level(logging.WARNING)
    with django_capture_on_commit_callbacks(execute=True):
        approve_case(case, actor=checkout_context.actor, amount="10.00", keep_membership=True)
    selected.assert_called_once()
    case.refresh_from_db()
    refund = Refund.objects.get(pk=case.refund_id)
    assert (case.status, refund.status, refund.external_refund_id, str(refund.amount)) == (
        "approved", "pending", None, "10.00")
    assert Refund.counted_total(payment) == refund.amount
    assert Payment.objects.filter(pk=payment.pk).values().get() == before
    assert list(ManualSettlement.objects.order_by("pk").values()) == receipts
    assert list(AuditLog.objects.exclude(pk__in=audit_ids).filter(action__startswith="payment.").order_by("pk")
                .values_list("action", flat=True)) == ["payment.refund_case_approved", "payment.refund_requested"]
    assert [(r.getMessage(), r.__dict__.get("refund_id")) for r in caplog.records
            if r.name == "apps.payments.services_refunds"] == [("payment_refund_outcome_unknown", refund.pk)]


@pytest.mark.parametrize("fault", FAULTS)
def test_waiver_survives_unconfirmed_native_close_with_retained_handle(
        fault, checkout_context, monkeypatch, caplog, django_capture_on_commit_callbacks):
    from apps.payments.reconciliation import waive
    payment = _payment(checkout_context, native=True)
    before = Payment.objects.filter(pk=payment.pk).values().get()
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    site = next(site for site in sites_for("stripe_close") if site.owner == "cancel_payment_intent")
    selected = sdk_for(monkeypatch, site, fault)
    caplog.set_level(logging.WARNING)
    with django_capture_on_commit_callbacks(execute=True):  # the page is closed after commit (decision 2198)
        waive(payment, checkout_context.actor)
        selected.assert_not_called()
    selected.assert_called_once()
    payment.refresh_from_db()
    assert (payment.status, payment.stripe_payment_intent_id) == ("waived", "pi_completion")
    assert payment.stripe_checkout_session_expired_at is None
    after = Payment.objects.filter(pk=payment.pk).values().get()
    mutable = {"status", "updated_at"}
    assert {k: v for k, v in after.items() if k not in mutable} == {k: v for k, v in before.items() if k not in mutable}
    assert list(AuditLog.objects.exclude(pk__in=audit_ids).filter(action__startswith="payment.").order_by("pk")
                .values_list("action", flat=True)) == ["payment.waived"]
    assert [(r.getMessage(), r.__dict__.get("payment_id")) for r in caplog.records
            if r.name == "apps.payments.reconciliation_rail"] == [("payment_intent_cancellation_unconfirmed", payment.pk)]


@pytest.mark.parametrize("fault", FAULTS)
def test_gateway_poll_keeps_unknown_checkout_and_ledger_unchanged(fault, checkout_context, monkeypatch, caplog):
    from apps.payments.gateway_poll import run_gateway_poll
    from apps.payments_rail import provider_poll
    payment = _payment(checkout_context)
    models = (Payment, Refund, ManualSettlement, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    site = next(site for site in sites_for("stripe_poll") if site.owner == "_stripe_checkout")
    selected = sdk_for(monkeypatch, site, fault)
    caplog.set_level(logging.INFO)
    assert run_gateway_poll(timezone.now(), makerspace_id=checkout_context.space.pk) == {
        "checkouts": 0, "refunds": 0, "skipped": 0, "failed": 0}
    selected.assert_called_once()
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    # The one line names the failure's class and code, never the provider's message.
    lines = [r for r in caplog.records if r.name == provider_poll.__name__]
    assert [(r.getMessage(), r.__dict__.get("payment_id")) for r in lines] == [
        (f"gateway_poll_checkout_failed payment_id={payment.pk} error_class={lines[0].error_class} "
         f"error_code={lines[0].error_code}", payment.pk)]
    assert_sanitized(caplog.records)
