"""backend-B25-r4 F2-F4: an extra hosting payment is "refunded" only when the provider says so."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from django.contrib.auth import get_user_model

from apps.audit.models import AuditLog
from apps.managed_hosting import billing, extra_payments, online, online_lookup, online_verify
from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from apps.space_controls.models import SpaceControlState
from tests.managed_hosting.test_checkout_idempotent_845 import world  # noqa: F401  (fixture)

ITEM = {"reference": "pay_1", "method": "online_razorpay", "amount_minor": 100, "failures": 0}
SETTINGS = SimpleNamespace(razorpay_key_id="id", secret=lambda _name: "s")


@pytest.mark.parametrize(("status", "outcome"), [("processed", "done"), ("pending", "pending"), ("failed", "failed")])
def test_the_providers_answer_decides(monkeypatch, status, outcome):
    post = Mock(return_value=Mock(json=lambda: {"status": status}))
    monkeypatch.setattr(requests, "post", post)
    assert extra_payments._send(SETTINGS, SimpleNamespace(pk=5), ITEM) == outcome
    assert post.call_args.kwargs["json"] == {"amount": 100, "notes": {"hosting_attempt": "hosting-extra-5-pay_1-0"}}
    assert post.call_args.kwargs["headers"] == {"X-Refund-Idempotency": "hosting-extra-5-pay_1-0"}


@pytest.mark.parametrize(("listed", "outcome"), [
    ([{"status": "processed", "amount": 100}], "done"), ([], "unknown"), (None, "unknown")])
def test_a_lost_answer_is_read_back(monkeypatch, listed, outcome):
    monkeypatch.setattr(requests, "post", Mock(side_effect=requests.Timeout()))
    answer = requests.Timeout() if listed is None else [Mock(json=lambda: {"items": listed})]
    monkeypatch.setattr(requests, "get", Mock(side_effect=answer))
    assert extra_payments._send(SETTINGS, SimpleNamespace(pk=5), ITEM) == outcome


def test_an_older_razorpay_link_is_named_by_its_event(monkeypatch):
    import hashlib
    import hmac
    import json

    monkeypatch.setattr(PlatformHostingBillingSettings, "current", lambda: SETTINGS)
    payload = json.dumps({"event": "payment_link.paid",
                          "payload": {"payment_link": {"entity": {"id": "plink_old"}}}}).encode()
    signature = hmac.new(b"s", payload, hashlib.sha256).hexdigest()
    assert online_verify.verify_razorpay(payload, signature).session_id == "plink_old"


@pytest.mark.parametrize(("state", "closed", "forgotten"), [
    ("dead", False, True), ("open", True, True), ("open", False, False)])
def test_old_pages_are_cleared_before_a_new_one(monkeypatch, state, closed, forgotten):
    forget = Mock()
    monkeypatch.setattr(online_lookup, "read_page", lambda *_: online_lookup.Page(state))
    monkeypatch.setattr(online_lookup, "close_page", lambda *_: closed)
    monkeypatch.setattr(online_lookup, "forget", forget)
    online_lookup.clear_unclosed(None, SimpleNamespace(pk=5, unclosed_pages=[["stripe", "cs_0"]]))
    assert forget.called == forgotten


@pytest.mark.django_db(transaction=True)
def test_a_refund_on_its_way_is_sent_once_and_finished_by_the_sweep(world, monkeypatch):
    _, invoice, _, _ = world
    actor = get_user_model().objects.create_superuser("b25-r4", "b25-r4@example.invalid", "x")
    billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=invoice.due_on)
    online.settle({"invoice_id": str(invoice.pk), "amount_minor": invoice.amount_minor,
                   "currency": invoice.currency, "reference": "pi_x", "method": "online_stripe"})
    send = Mock(return_value="pending")
    monkeypatch.setattr(extra_payments, "_send", send)
    extra_payments.refund_extra_payment(actor, invoice.pk, "pi_x")
    with pytest.raises(Exception, match="already sent"):
        extra_payments.refund_extra_payment(actor, invoice.pk, "pi_x")
    invoice.refresh_from_db()
    assert send.call_count == 1 and not extra_payments.extra_payments_for([invoice])[invoice.pk][0]["refunded"]
    monkeypatch.setattr(extra_payments, "_read", lambda *_: "done")
    online_lookup.unpaid_pages()
    online_lookup.unpaid_pages()
    assert AuditLog.objects.filter(action=extra_payments.REFUNDED).count() == 1


@pytest.mark.django_db(transaction=True)
def test_a_wrong_amount_payment_can_be_refunded_once_the_invoice_is_closed(world):
    _, invoice, _, _ = world
    actor = get_user_model().objects.create_superuser("b25-r4m", "b25-r4m@example.invalid", "x")
    online.settle({"invoice_id": str(invoice.pk), "amount_minor": 1, "currency": invoice.currency,
                   "reference": "pi_short", "method": "online_stripe"})
    assert extra_payments.extra_payments_for([invoice])[invoice.pk] == []
    billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=invoice.due_on)
    invoice.refresh_from_db()
    assert extra_payments.extra_payments_for([invoice])[invoice.pk][0]["reference"] == "pi_short"


@pytest.mark.django_db(transaction=True)
def test_an_overdue_space_with_a_running_old_debit_is_left_alone(world):
    space, invoice, _, _ = world
    HostingInvoice.objects.filter(pk=invoice.pk).update(unclosed_pages=[["stripe", "cs_old"]])
    later = invoice.due_on.replace(year=invoice.due_on.year + 1)
    PlatformHostingBillingSettings.objects.update_or_create(pk=1, defaults={"auto_enforce_enabled": True})
    billing.enforce_overdue(later, unpaid=set())
    assert not SpaceControlState.objects.filter(makerspace=space, read_only_at__isnull=False).exists()


@pytest.mark.parametrize(("failures", "outcome"), [(1, "unknown"), (0, "failed")])
def test_an_earlier_failed_attempt_does_not_answer_for_this_one(monkeypatch, failures, outcome):
    monkeypatch.setattr(requests, "post", Mock(side_effect=requests.Timeout()))
    # The listed failure carries this attempt's mark when no earlier attempt failed, else the earlier one's.
    mark = {"hosting_attempt": "hosting-extra-5-pay_1-0"}
    listed = Mock(json=lambda: {"items": [{"status": "failed", "amount": 100, "notes": mark}]})
    monkeypatch.setattr(requests, "get", Mock(return_value=listed))
    assert extra_payments._send(SETTINGS, SimpleNamespace(pk=5), {**ITEM, "failures": failures}) == outcome


def test_a_page_paid_while_it_was_being_closed_gives_no_new_page(monkeypatch):
    pages = iter([online_lookup.Page("open"), online_lookup.Page("paid")])
    settled = Mock(side_effect=online_lookup.InvoicePaid())
    monkeypatch.setattr(online_lookup, "read_page", lambda *_: next(pages))
    monkeypatch.setattr(online_lookup, "close_page", lambda *_: False)
    monkeypatch.setattr(online_lookup, "settle_found", settled)
    with pytest.raises(online_lookup.InvoicePaid):
        online_lookup.clear_unclosed(None, SimpleNamespace(pk=5, unclosed_pages=[["stripe", "cs_0"]]))
    assert settled.called


@pytest.mark.django_db(transaction=True)
def test_a_refund_that_fails_later_is_told_once_to_the_operator_and_the_payer(world, monkeypatch):
    from apps.integrations.models import EmailLog
    from apps.managed_hosting.billing_notices import recipients

    _, invoice, _, _ = world
    actor = get_user_model().objects.create_superuser("b25-d15", "b25-d15@example.invalid", "x")
    billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=invoice.due_on)
    online.settle({"invoice_id": str(invoice.pk), "amount_minor": invoice.amount_minor,
                   "currency": invoice.currency, "reference": "pi_x", "method": "online_stripe"})
    monkeypatch.setattr(extra_payments, "_send", Mock(return_value="pending"))
    extra_payments.refund_extra_payment(actor, invoice.pk, "pi_x")
    invoice.refresh_from_db()
    monkeypatch.setattr(extra_payments, "_read", lambda *_: "failed")
    for _ in range(2):
        online_lookup.unpaid_pages()
    told = list(EmailLog.objects.filter(event="hosting_invoice_refund_failed").values_list("recipient_id", flat=True))
    managers, operators = recipients(invoice)
    assert actor.pk in operators and sorted(told) == sorted(managers | operators)


@pytest.mark.django_db(transaction=True)
def test_a_refund_that_arrives_after_all_is_closed_and_a_late_failure_reopens_it(world, monkeypatch):
    from datetime import timedelta

    from django.core.cache import cache
    from django.utils import timezone

    from apps.integrations.models import EmailLog
    from apps.managed_hosting.billing_notices import recipients

    _, invoice, _, _ = world
    actor = get_user_model().objects.create_superuser("b25-h4", "b25-h4@example.invalid", "x")
    billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=invoice.due_on)
    online.settle({"invoice_id": str(invoice.pk), "amount_minor": invoice.amount_minor,
                   "currency": invoice.currency, "reference": "pi_h4", "method": "online_stripe"})
    monkeypatch.setattr(extra_payments, "_send", Mock(return_value="unknown"))
    extra_payments.refund_extra_payment(actor, invoice.pk, "pi_h4")
    later = timezone.now() + timedelta(hours=2)
    monkeypatch.setattr(extra_payments, "timezone", SimpleNamespace(now=lambda: later))
    monkeypatch.setattr(extra_payments, "_read", lambda *_: "none")
    online_lookup.unpaid_pages()
    monkeypatch.setattr(extra_payments, "_read", lambda *_: "done")
    online_lookup.unpaid_pages()
    invoice.refresh_from_db()
    managers, _ = recipients(invoice)
    closing = EmailLog.objects.filter(event="hosting_invoice_refund_made")
    assert sorted(closing.values_list("recipient_id", flat=True)) == sorted(managers)

    def failed(_settings, item):
        item["own_failed"] = True
        return "none"

    cache.delete(f"hosting-extra-made:{invoice.pk}:pi_h4")
    monkeypatch.setattr(extra_payments, "_read", failed)
    online_lookup.unpaid_pages()
    item = extra_payments.extra_payments_for([invoice])[invoice.pk][0]
    assert not item["refunded"] and item["failures"] == 1
    assert AuditLog.objects.filter(action=extra_payments.REVERSED).count() == 1


@pytest.mark.django_db(transaction=True)
def test_a_space_with_an_open_extra_payment_is_purged_only_with_the_confirmation(world):
    from apps.makerspaces import lifecycle
    from apps.managed_hosting.purge_hold import PurgeRefusedHostingMoney
    from apps.payments.models import Payment

    space, invoice, _, _ = world
    actor = get_user_model().objects.create_superuser("b25-j1c", "b25-j1c@example.invalid", "x")
    billing.record_payment(actor, invoice.pk, method="cash", reference="R1", received_on=invoice.due_on)
    online.settle({"invoice_id": str(invoice.pk), "amount_minor": invoice.amount_minor,
                   "currency": invoice.currency, "reference": "pi_j1c", "method": "online_stripe"})
    Payment.objects.filter(makerspace=space).update(status=Payment.Status.CANCELLED)
    lifecycle.archive(space, actor)
    space.refresh_from_db()
    with pytest.raises(PurgeRefusedHostingMoney):
        lifecycle.purge(space, actor)
    lifecycle.purge(space, actor, confirm_hosting_money=True)
    kept = AuditLog.objects.get(action="managed_hosting.extra_payment_settled_outside")
    assert kept.makerspace_id is None and kept.meta["reference"] == "pi_j1c"
