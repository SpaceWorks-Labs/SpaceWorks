"""backend-B25: a delayed payment that failed frees the invoice for a new checkout."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import stripe

from apps.audit.models import AuditLog
from apps.managed_hosting import online
from apps.managed_hosting.models import HostingInvoice

from tests.managed_hosting.test_checkout_idempotent_845 import world  # noqa: F401


def _verify(monkeypatch, event_type, session_id, invoice_id="5", amount=100, currency="inr"):
    monkeypatch.setattr(online.PlatformHostingBillingSettings, "current",
                        lambda: SimpleNamespace(secret=lambda _name: "whsec_test"))
    status = "unpaid" if event_type.endswith("failed") else "paid"
    session = {"id": session_id, "payment_status": status, "metadata": {"hosting_invoice_id": invoice_id},
               "amount_total": amount, "currency": currency, "payment_intent": "pi_" + session_id}
    monkeypatch.setattr(stripe.Webhook, "construct_event",
                        lambda *_args: {"type": event_type, "data": {"object": session}})
    return online.verify_stripe(b"{}", "signature")


def test_a_failed_delayed_payment_names_the_page_to_release(monkeypatch):
    event = _verify(monkeypatch, "checkout.session.async_payment_failed", "cs_1")
    assert event == {"invoice_id": "5", "failed_session": "cs_1"}


@pytest.mark.django_db
def test_the_failed_page_is_released_once_and_a_new_one_opens(world, monkeypatch):
    space, invoice, create, retrieve = world
    online.start_checkout(space.pk, invoice.pk)
    failed = _verify(monkeypatch, "checkout.session.async_payment_failed", "cs_1", str(invoice.pk), 100)
    online.settle(failed)
    online.settle(failed)  # redelivery
    assert HostingInvoice.objects.get(pk=invoice.pk).provider_session_id == ""
    assert AuditLog.objects.filter(action="managed_hosting.invoice_checkout_released").count() == 1
    create.return_value = {"id": "cs_2", "url": "https://pay.invalid/2"}
    assert online.start_checkout(space.pk, invoice.pk) == "https://pay.invalid/2"
    online.settle(failed)  # a late redelivery must not release the newer page
    assert HostingInvoice.objects.get(pk=invoice.pk).provider_session_id == "cs_2"
    assert retrieve.call_count == 0


@pytest.mark.django_db(transaction=True)
def test_a_late_success_of_the_old_page_settles_once_and_closes_the_new_one(world, monkeypatch):
    space, invoice, create, _ = world
    expire = Mock()
    monkeypatch.setattr(stripe.checkout.Session, "expire", expire)
    online.start_checkout(space.pk, invoice.pk)
    online.settle(_verify(monkeypatch, "checkout.session.async_payment_failed", "cs_1", str(invoice.pk)))
    create.return_value = {"id": "cs_2", "url": "https://pay.invalid/2"}
    online.start_checkout(space.pk, invoice.pk)
    late = _verify(monkeypatch, "checkout.session.async_payment_succeeded", "cs_1", str(invoice.pk))
    assert online.settle(late) is True
    assert online.settle(late) is False
    row = HostingInvoice.objects.get(pk=invoice.pk)
    assert row.status == HostingInvoice.Status.PAID and row.provider_session_id == ""
    assert row.receipts.count() == 1 and expire.call_args.args == ("cs_2",)


@pytest.mark.django_db(transaction=True)
def test_the_billing_contacts_hear_of_a_failed_delayed_payment_once(world, monkeypatch):
    space, invoice, create, _ = world
    online.start_checkout(space.pk, invoice.pk)
    failed = _verify(monkeypatch, "checkout.session.async_payment_failed", "cs_1", str(invoice.pk), 100)
    online.settle(failed)
    online.settle(failed)  # redelivery
    notices = AuditLog.objects.filter(action="platform.hosting_invoice_notice", meta__kind="payment_failed")
    assert notices.count() == 1 and notices.get().meta["operator_ids"] == []
