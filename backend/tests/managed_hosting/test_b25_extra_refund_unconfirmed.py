"""A hosting refund the provider does not show is not called failed: the same request is repeated under the same
key, and only a refusal the provider really gave starts a new one. No database, no network."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
import requests
from django.utils import timezone

from apps.managed_hosting import billing_notices, extra_payments, online_lookup

PROVIDERS = ("online_stripe", "online_razorpay")


class Provider:
    """One provider account: idempotent by key; `mode` is how the next create answers."""

    def __init__(self):
        self.mode, self.keys, self.refunds = "timeout", [], []

    def create(self, key):
        self.keys.append(key)
        if self.mode == "timeout":
            raise requests.Timeout("slow")
        if self.mode in ("refuses", "already"):
            already = self.mode == "already"
            said = "The payment has been fully refunded already" if already else "Not enough balance"
            error = requests.HTTPError(response=NS(status_code=400, json=lambda: {"error": {"description": said}}))
            error.code = "charge_already_refunded" if already else "balance_insufficient"
            raise error
        self.refunds.append({"status": "processed", "amount": 100, "metadata": {"hosting_attempt": key}})
        return self.refunds[-1]


class Cache(dict):
    def add(self, key, value, timeout):
        return False if key in self else self.update({key: value}) or True

    def set(self, key, value, timeout):
        self[key] = value


class Log(list):
    def record(self, actor, action, *, target, meta, **_):
        self.append(NS(pk=len(self), action=action, target_id=str(target.pk), meta=meta, created_at=timezone.now()))

    def filter(self, *, action__in=None, action=None, **_):
        rows = [row for row in self if row.action in (action__in or (action,))]
        return NS(order_by=lambda *_: rows,
                  values_list=lambda *a, **k: [row.target_id for row in rows])


@pytest.fixture
def world(monkeypatch):
    log, provider, told = Log(), Provider(), []
    invoice = NS(pk=1, status="void", currency="INR", makerspace=None)
    log.record(None, extra_payments.FOUND, target=invoice,
               meta={"reference": "p_1", "method": "", "paid_amount_minor": 100, "reason": "invoice_void"})
    invoices = MagicMock()
    invoices.objects.filter.return_value.first.return_value = invoice
    invoices.objects.filter.return_value.order_by.return_value = [invoice]
    invoices.Status.OPEN = "open"
    receipts = MagicMock()
    receipts.objects.filter.return_value.values_list.return_value = []
    monkeypatch.setattr(extra_payments, "HostingInvoice", invoices)
    monkeypatch.setattr(extra_payments, "HostingInvoiceReceipt", receipts)
    monkeypatch.setattr(extra_payments, "AuditLog", NS(objects=log))
    monkeypatch.setattr(extra_payments, "audit", log)
    monkeypatch.setattr(extra_payments, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(extra_payments, "lock_audited_rows", lambda *a, **k: MagicMock())
    monkeypatch.setattr(extra_payments, "require_platform_superadmin", lambda actor: None)
    monkeypatch.setattr(extra_payments, "PlatformHostingBillingSettings", MagicMock())
    monkeypatch.setattr(extra_payments, "_tell", lambda _invoice, slot: told.append(slot))
    cache = Cache()
    monkeypatch.setattr(extra_payments, "cache", cache, raising=False)
    api = Mock()
    api.refunds.create.side_effect = lambda params, options: provider.create(options["idempotency_key"])
    api.refunds.list.side_effect = lambda params: {"data": list(provider.refunds)}
    monkeypatch.setattr(online_lookup, "stripe_api", lambda row: api)

    def answer(value):
        return Mock(json=lambda: value)

    monkeypatch.setattr(requests, "post", lambda url, headers=None, **_: answer(
        provider.create(headers["X-Refund-Idempotency"])))
    monkeypatch.setattr(requests, "get", lambda url, **_: answer({"items": list(provider.refunds)}))

    def press(method):
        log[0].meta["method"] = method
        extra_payments.refund_extra_payment(NS(), 1, "p_1")

    def state():
        return extra_payments.extra_payments_for([invoice])[1][0]

    def hour_later():
        for row in log:
            row.created_at -= timedelta(hours=2)
        extra_payments.follow_refund(NS(razorpay_key_id="id", secret=lambda name: "s"), invoice, "p_1")

    return NS(log=log, provider=provider, told=told, press=press, state=state, hour_later=hour_later,
              invoice=invoice, cache=cache)


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_late_arrival_after_a_timeout_is_recorded_as_refunded(world, method):
    world.press(method)
    world.hour_later()
    assert world.state()["unconfirmed"] and not world.state()["failures"]
    assert world.told == ["refund-unconfirmed:p_1:0"]
    assert extra_payments.pending_refunds() == [(world.invoice, "p_1")]  # still asked about
    world.hour_later()
    assert world.told == ["refund-unconfirmed:p_1:0"]  # said once
    world.provider.refunds.append({"status": "processed", "amount": 100})
    world.hour_later()
    assert world.state()["refunded"] and not world.state()["unconfirmed"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_refund_never_made_is_sent_again_under_the_same_key(world, method):
    world.press(method)
    world.hour_later()
    world.provider.mode = "accepts"
    world.press(method)
    assert world.provider.keys == ["hosting-extra-1-p_1-0"] * 2
    assert world.state()["refunded"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_only_a_real_refusal_starts_a_new_key(world, method):
    world.provider.mode = "refuses"
    with pytest.raises(extra_payments.SpaceControlConflict):
        world.press(method)
    assert world.state()["failures"] == 1 and not world.state()["unconfirmed"]
    world.provider.mode = "accepts"
    world.press(method)
    assert world.provider.keys == ["hosting-extra-1-p_1-0", "hosting-extra-1-p_1-1"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_already_refunded_is_not_taken_as_made_without_the_list(world, method):
    world.press(method)
    world.hour_later()
    world.provider.mode = "already"  # the provider says so, and its list shows nothing
    with pytest.raises(extra_payments.SpaceControlConflict):
        world.press(method)
    assert not world.state()["refunded"] and not world.state()["failures"]
    assert extra_payments.pending_refunds() == [(world.invoice, "p_1")]


@pytest.mark.parametrize("variant", ["failed", "unconfirmed"])
def test_the_notice_does_not_say_failed_while_it_may_still_arrive(monkeypatch, variant):
    slot = "refund-unconfirmed:p_1:0" if variant == "unconfirmed" else "refund:p_1:1"
    monkeypatch.setattr(billing_notices, "_receipt", lambda _id: NS(meta={"revision": f"2027-01-01:{slot}"}))
    invoices = MagicMock()
    invoices.objects.filter.return_value.values_list.return_value.first.return_value = "INV-1"
    monkeypatch.setattr(billing_notices, "HostingInvoice", invoices)
    text = billing_notices.render(NS(event="hosting_invoice_refund_failed", source_id="1", context={"receipt_id": 1},
                                     makerspace=NS(slug="s")))["text"]
    assert ("so far" in text) is (variant == "unconfirmed")
    assert ("did not go through" in text) is (variant == "failed")
