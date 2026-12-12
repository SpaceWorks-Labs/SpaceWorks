"""Real Stripe SDK verification must settle hosting invoices exactly once (decision 595)."""
import json
import time
from datetime import date

import pytest
import stripe
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.managed_hosting import billing
from apps.managed_hosting.models import HostingInvoiceReceipt, PlatformHostingBillingSettings
from tests.r2_superadmin_local.helpers import api, space, superadmin

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]
SECRET = "whsec_defects_f_hosting"


def _invoice(settings):
    settings.MANAGED_PLANS_ENABLED = True
    settings.MANAGED_BILLING_ONLINE_ENABLED = True
    lab = space("defects-f-hosting")
    invoice = billing.create_invoice(superadmin("defects-f-root"), {
        "makerspace_id": lab.pk, "amount_minor": 5000, "currency": "usd",
        "description": "Hosting", "due_on": date.today(),
    })
    platform = PlatformHostingBillingSettings.load()
    platform.provider = "stripe"
    platform.set_secret("stripe_webhook_secret", SECRET)
    platform.save()
    return invoice


def _payload(invoice):
    raw = json.dumps({
        "id": "evt_defects_f", "object": "event", "type": "checkout.session.completed",
        "data": {"object": {
            "id": "cs_defects_f", "object": "checkout.session", "payment_status": "paid",
            "metadata": {"hosting_invoice_id": str(invoice.pk)}, "amount_total": 5000,
            "currency": "usd", "payment_intent": "pi_defects_f",
        }},
    })
    stamp = int(time.time())
    # Use Stripe's signing helper and the real construct_event parser, without mocks.
    signature = stripe.WebhookSignature._compute_signature(f"{stamp}.{raw}", SECRET)
    return raw.encode(), f"t={stamp},v1={signature}"


def _send(raw, signature):
    return api().post(reverse("managed-hosting-stripe-webhook"), raw, content_type="application/json",
                      HTTP_STRIPE_SIGNATURE=signature)


def test_real_signed_paid_hosting_event_settles_once_with_one_receipt_and_audit(settings):
    invoice = _invoice(settings)
    raw, signature = _payload(invoice)
    audits = AuditLog.objects.count()
    first = _send(raw, signature)
    assert (first.status_code, first.data) == (200, {"received": True})
    invoice.refresh_from_db()
    assert invoice.status == "paid"
    assert invoice.paid_at is not None
    paid_at = invoice.paid_at
    assert list(invoice.receipts.values_list("method", "reference", "amount_minor")) == [
        (HostingInvoiceReceipt.Method.ONLINE_STRIPE, "pi_defects_f", 5000)]
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "managed_hosting.invoice_paid", "platform.hosting_invoice_notice"]  # decision 605(b): a paid notice follows settlement
    after = AuditLog.objects.count()
    replay = _send(raw, signature)
    assert (replay.status_code, replay.data) == (200, first.data)
    invoice.refresh_from_db()
    assert (invoice.status, invoice.paid_at, invoice.receipts.count()) == ("paid", paid_at, 1)
    assert AuditLog.objects.count() == after


@pytest.mark.parametrize("switch", ["MANAGED_PLANS_ENABLED", "MANAGED_BILLING_ONLINE_ENABLED"])
def test_signed_hosting_event_is_refused_while_either_switch_is_off_then_settles(settings, switch):
    invoice = _invoice(settings)
    raw, signature = _payload(invoice)
    audits = AuditLog.objects.count()
    setattr(settings, switch, False)
    refused = _send(raw, signature)
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    invoice.refresh_from_db()
    assert (invoice.status, invoice.receipts.count(), AuditLog.objects.count()) == ("open", 0, audits)
    setattr(settings, switch, True)
    restored = _send(raw, signature)
    assert (restored.status_code, restored.data) == (200, {"received": True})
    invoice.refresh_from_db()
    assert (invoice.status, invoice.receipts.count()) == ("paid", 1)
