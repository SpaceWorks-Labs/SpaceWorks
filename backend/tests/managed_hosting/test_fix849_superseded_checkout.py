"""FIX-849: a superseded hosting checkout is closed at the provider, and a paid event whose amount differs from
the invoice is flagged for staff instead of settling."""
from unittest.mock import Mock

import pytest
import stripe
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting import online
from apps.managed_hosting.models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def sdk_session(values):
    """A real SDK object: it has no dict methods."""
    return stripe.checkout.Session.construct_from(values, "sk_test_unused")


@pytest.fixture
def world(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider = "stripe"
    cfg.set_secret("stripe_secret_key", "sk_849")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    space = make_space("checkout-849")
    invoice = HostingInvoice.objects.create(
        number="F849-1", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
        description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate())
    create = Mock(return_value={"id": "cs_1", "url": "https://pay.invalid/1"})
    retrieve = Mock(return_value=sdk_session({"status": "open", "url": "https://pay.invalid/1"}))
    expire = Mock(return_value={})
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", retrieve)
    monkeypatch.setattr(stripe.checkout.Session, "expire", expire)
    return space, invoice, create, retrieve, expire


def _replace(world, expire_error=None):
    space, invoice, create, retrieve, expire = world
    online.start_checkout(space.pk, invoice.pk)
    retrieve.return_value = sdk_session({"status": "open", "url": "https://pay.invalid/1", "amount_total": 999, "currency": "inr"})
    create.return_value = {"id": "cs_2", "url": "https://pay.invalid/2"}
    if expire_error:
        expire.side_effect = expire_error
    return online.start_checkout(space.pk, invoice.pk)


def test_replacing_a_mismatched_session_expires_the_old_one(world):
    assert _replace(world) == "https://pay.invalid/2"
    expire = world[4]
    assert expire.call_count == 1 and expire.call_args.args == ("cs_1",)


def test_close_failure_still_returns_the_new_session(world):
    assert _replace(world, RuntimeError("provider down")) == "https://pay.invalid/2"
    assert HostingInvoice.objects.get(pk=world[1].pk).provider_session_id == "cs_2"


def test_razorpay_replacement_cancels_the_old_link(world, monkeypatch):
    space, invoice, *_ = world
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider, cfg.razorpay_key_id = "razorpay", "rzp_849"
    cfg.set_secret("razorpay_key_secret", "secret")
    cfg.set_secret("razorpay_webhook_secret", "whsec_test")
    cfg.save()
    HostingInvoice.objects.filter(pk=invoice.pk).update(provider="razorpay", provider_session_id="plink_1")
    get = Mock(return_value=Mock(json=lambda: {"status": "created", "short_url": "https://r.invalid/1",
                                               "amount": 999, "currency": "INR"}))
    post = Mock(side_effect=[Mock(), Mock(json=lambda: {"id": "plink_2", "short_url": "https://r.invalid/2"})])
    monkeypatch.setattr(online.requests, "get", get)
    monkeypatch.setattr(online.requests, "post", post)
    assert online.start_checkout(space.pk, invoice.pk) == "https://r.invalid/2"
    assert post.call_args_list[0].args[0].endswith("/payment_links/plink_1/cancel")


def _event(amount, currency="INR"):
    return {"invoice_id": str(world_invoice_id()), "amount_minor": amount, "currency": currency,
            "reference": "pi_849", "method": HostingInvoiceReceipt.Method.ONLINE_STRIPE}


_ID = []


def world_invoice_id():
    return _ID[0]


def test_amount_mismatch_does_not_settle_and_flags_once(world):
    _ID[:] = [world[1].pk]
    assert online.settle(_event(999)) is False
    assert online.settle(_event(999)) is False  # webhook retry
    invoice = HostingInvoice.objects.get(pk=world[1].pk)
    assert invoice.status == HostingInvoice.Status.OPEN and not invoice.receipts.exists()
    rows = AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch", target_id=str(invoice.pk))
    assert rows.count() == 1 and rows[0].meta["paid_amount_minor"] == 999 and rows[0].meta["invoice_amount_minor"] == 100


def test_currency_mismatch_is_flagged(world):
    _ID[:] = [world[1].pk]
    assert online.settle(_event(100, "USD")) is False
    assert AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch").count() == 1


def test_matching_event_settles_exactly_once(world):
    _ID[:] = [world[1].pk]
    assert online.settle(_event(100)) is True
    assert online.settle(_event(100)) is False
    invoice = HostingInvoice.objects.get(pk=world[1].pk)
    assert invoice.status == HostingInvoice.Status.PAID and invoice.receipts.count() == 1
    assert not AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch").exists()
