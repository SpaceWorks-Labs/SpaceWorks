from datetime import time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventOrder, EventSeries
from apps.payments import refund_dispatch_recovery, stripe_client
from apps.payments.gateway_poll import run_gateway_poll
from apps.payments.models import Payment, PaymentCaptureFlag, PaymentDocument, Refund, RefundCase
from apps.payments.resolution import source_for_payment
from tests.l5_local.helpers import switch
from tests.payments.test_refunds import FakeStripe, paid_deposit, stripe_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("captured", [True, False], ids=["missed-webhook", "confirmed-expiry"])
def test_poller_reconciles_the_checkout_left_on_a_cancelled_series_pass(monkeypatch, captured):
    space, buyer = stripe_space("poll-cancelled-series", monkeypatch, [])
    switch(space, "billing.capture_flags", on=True)
    now = timezone.now()
    series = EventSeries.objects.create(
        makerspace=space, title="Workshop series", recurrence_timezone="UTC",
        dtstart_local_date=now.date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=60,
    )
    details = dict(makerspace=space, buyer=buyer, kind="pass", series=series,
                   currency="usd", subtotal=Decimal("30"), total=Decimal("30"))
    keeper = EventOrder.objects.create(**details)
    duplicate = EventOrder.objects.create(**details, status="cancelled", closed_at=now)
    payment = Payment.objects.create(
        makerspace=space, member=buyer, created_by=buyer, subject_type="event_order", subject_id=duplicate.pk,
        amount=Decimal("30"), currency="usd", status="canceled", stripe_checkout_session_id="cs_duplicate",
    )
    result = ({"payment_status": "paid", "payment_intent": "pi_duplicate", "amount_total": 3000, "currency": "usd"}
              if captured else {"payment_status": "unpaid", "status": "expired"})
    retrieve = Mock(side_effect=[{"payment_status": "unpaid", "status": "open"}, result])
    stripe = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=SimpleNamespace(retrieve=retrieve))))
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: stripe)

    assert run_gateway_poll(now + timedelta(days=8), makerspace_id=space.pk) == {
        "checkouts": 0, "refunds": 0, "skipped": 0, "failed": 0,
    }
    assert run_gateway_poll(now + timedelta(days=8), makerspace_id=space.pk) == {
        "checkouts": 1, "refunds": 0, "skipped": 0, "failed": 0,
    }
    assert run_gateway_poll(now + timedelta(days=8), makerspace_id=space.pk) == {
        "checkouts": 0, "refunds": 0, "skipped": 0, "failed": 0,
    }
    assert [call.args for call in retrieve.call_args_list] == [("cs_duplicate",), ("cs_duplicate",)]
    payment.refresh_from_db()
    keeper.refresh_from_db()
    duplicate.refresh_from_db()
    assert (keeper.status, duplicate.status, payment.stripe_checkout_session_id) == ("pending", "cancelled", "cs_duplicate")
    if captured:
        flag = PaymentCaptureFlag.objects.get(payment=payment)
        case = RefundCase.objects.get(payment=payment)
        assert (payment.status, payment.stripe_payment_intent_id) == ("paid_online", "pi_duplicate")
        assert (flag.kind, flag.prior_status, flag.refund_case_id) == ("late", "canceled", case.pk)
        assert (case.status, case.separate_capture, case.due_amount) == ("open", True, Decimal("30"))
    else:
        assert payment.status == "canceled"
        assert AuditLog.objects.get(
            makerspace=space, action="payment.checkout_abandoned", target_id=str(payment.pk),
        ).meta == {"provider": "stripe", "provider_confirmed_closed": True}
        assert not RefundCase.objects.filter(payment=payment).exists()
    assert not Refund.objects.filter(payment=payment).exists()
    assert not PaymentDocument.objects.filter(payment=payment, kind="receipt").exists()


def test_refund_recovery_audits_a_full_blocked_batch_and_continues_after_a_row_failure(monkeypatch):
    space, actor = stripe_space("refund-recovery-progress", monkeypatch, [{"id": "re_ready", "status": "succeeded"}])
    retired = paid_deposit(space, actor, amount="1000", intent="pi_retired")
    unavailable = paid_deposit(space, actor, intent="pi_failure")
    ready = paid_deposit(space, actor, intent="pi_ready")
    fields = dict(amount=Decimal("1"), currency="usd", provider="stripe", created_by=actor, dispatch_requested=True)
    blocked = Refund.objects.bulk_create(
        [Refund(payment=retired, **fields) for _ in range(refund_dispatch_recovery.BATCH_SIZE)],
    )
    failed_row = Refund.objects.create(payment=unavailable, **fields)
    sendable = Refund.objects.create(payment=ready, **fields)

    def credentials(payment):
        if payment.pk == retired.pk:
            return None
        if payment.pk == unavailable.pk:
            raise RuntimeError("Could not read this credential")
        return source_for_payment(payment)

    monkeypatch.setattr(refund_dispatch_recovery, "source_for_payment", credentials)
    monkeypatch.setattr("apps.payments_rail.provider_poll.find_refund", lambda *_: None)
    for _ in range(2):
        refund_dispatch_recovery.resume_refund_dispatches(makerspace_id=space.pk)

    sendable.refresh_from_db()
    failed_row.refresh_from_db()
    assert (sendable.status, sendable.external_refund_id) == ("succeeded", "re_ready")
    assert (failed_row.status, failed_row.dispatch_attempted_at) == ("pending", None)
    assert len(FakeStripe.calls) == 1
    params, options = FakeStripe.calls[0]
    assert (params["payment_intent"], options["idempotency_key"]) == ("pi_ready", f"payment-refund-{sendable.pk}")
    assert set(retired.refunds.values_list("status", "dispatch_attempted_at")) == {("pending", None)}
    events = AuditLog.objects.filter(makerspace=space, action="payment.refund_dispatch_blocked")
    assert events.count() == len(blocked)
    assert {(event.meta["refund_id"], event.meta["reason"]) for event in events} == {
        (refund.pk, "provider_credentials_unavailable") for refund in blocked
    }
