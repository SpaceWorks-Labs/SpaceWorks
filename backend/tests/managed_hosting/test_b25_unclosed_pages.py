"""backend-B25-r3 F3: money on the page of a closed or replaced hosting invoice is found without a webhook."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.managed_hosting import billing, extra_payments, online, online_lookup
from apps.managed_hosting.models import HostingInvoice
from tests.managed_hosting.test_checkout_idempotent_845 import sdk_session, world  # noqa: F401  (fixture)

PAID = online_lookup.Page("paid", event={"invoice_id": "5"})


@pytest.mark.parametrize(("state", "closed", "kept"), [
    ("paid", True, False), ("failed", True, False), ("dead", True, False),
    ("pending", True, True), ("open", True, False), ("open", False, True),
])
def test_an_unclosed_page_is_kept_until_its_result_is_known(monkeypatch, state, closed, kept):
    page = PAID if state == "paid" else online_lookup.Page(state)
    monkeypatch.setattr(online_lookup, "read_page", lambda *_: page)
    monkeypatch.setattr(online_lookup, "close_page", lambda *_: closed)
    settle, forget = Mock(), Mock()
    monkeypatch.setattr(online, "settle", settle)
    monkeypatch.setattr(online_lookup, "forget", forget)
    online_lookup._apply_unclosed(None, SimpleNamespace(pk=5), "stripe", "cs_1", set())
    assert forget.called == (not kept) and settle.called == (state == "paid")


def test_an_open_page_is_not_dropped_by_a_hand_recorded_payment(monkeypatch):
    invoice = SimpleNamespace(provider="stripe", provider_session_id="cs_1", unclosed_pages=[], save=Mock())
    monkeypatch.setattr(billing.transaction, "on_commit", Mock())
    billing._clear_checkout(invoice, None)
    assert invoice.unclosed_pages == [["stripe", "cs_1"]] and invoice.provider_session_id == ""


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("closing", ["paid_by_hand", "voided"])
def test_the_late_debit_of_a_closed_invoice_is_flagged_once_and_refunded_only_on_request(
        world, monkeypatch, closing):
    from django.contrib.auth import get_user_model

    space, invoice, _, retrieve = world
    actor = get_user_model().objects.create_superuser("b25-root", "b25-root@example.invalid", "x")
    online.start_checkout(space.pk, invoice.pk)
    monkeypatch.setattr(online, "_stripe_close", lambda *_: False)
    today = invoice.due_on
    if closing == "voided":
        billing.void(actor, invoice.pk, "Raised twice")
    else:
        with pytest.raises(Exception, match="payment page is open"):
            billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=today)
        billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=today,
                               close_open_page=True)
    retrieve.return_value = sdk_session({"id": "cs_1", "status": "complete", "payment_status": "paid",
                                         "payment_intent": "pi_late", "amount_total": invoice.amount_minor,
                                         "currency": invoice.currency.lower()})
    online_lookup.unpaid_pages()
    online_lookup.unpaid_pages()

    flagged = AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch", target_id=str(invoice.pk))
    assert flagged.count() == 1 and HostingInvoice.objects.get(pk=invoice.pk).unclosed_pages == []
    send = Mock(return_value="done")
    monkeypatch.setattr(extra_payments, "_send", send)
    assert not send.called
    extra_payments.refund_extra_payment(actor, invoice.pk, "pi_late")
    assert send.call_count == 1
    assert extra_payments.extra_payments_for([invoice])[invoice.pk][0]["refunded"]
