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
from tests.payments.test_razorpay_refund_sync import _paid_razorpay_deposit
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
    expire = Mock(return_value={"status": "open"})  # the provider does not confirm the close: ask again next sweep
    sessions = SimpleNamespace(retrieve=retrieve, expire=expire)
    stripe = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions)))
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
    expire.assert_called_once_with("cs_duplicate")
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


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("provider_state", ["absent", "processed", "unavailable", "expired_key"])
def test_pre_0059_pending_refunds_lookup_before_reusing_the_original_provider_key(monkeypatch, provider_state):
    from hashlib import sha256
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    space, actor = stripe_space("legacy-refund-recovery", monkeypatch, [])
    payment = paid_deposit(space, actor, intent="pi_pre_0059")
    now = timezone.now()
    key = "legacy-approval"
    refund = Refund.objects.create(
        payment=payment, amount=Decimal("3"), currency="usd", provider="stripe", created_by=actor,
        request_key_hash=sha256(key.encode()).hexdigest(),
    )
    legacy_time = now - (timedelta(days=2) if provider_state == "expired_key" else timedelta(minutes=10))
    Refund.objects.filter(pk=refund.pk).update(created_at=legacy_time)
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    executor.migrate([("payments", "0059_refund_dispatch_intent")])
    MigrationExecutor(connection).migrate(leaves)
    refund.refresh_from_db()
    assert (refund.dispatch_requested, refund.dispatch_attempted_at) == (True, legacy_time)

    refund_api = Mock()
    refund_api.list.side_effect = (
        TimeoutError("Refund listing timed out") if provider_state == "unavailable" else None
    )
    refund_api.list.return_value = {
        "has_more": False,
        "data": [{"id": "re_existing", "status": "succeeded", "metadata": {"refund_id": str(refund.pk)}}]
        if provider_state == "processed" else [],
    }
    refund_api.create.return_value = {"id": "re_recovered", "status": "succeeded"}
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: SimpleNamespace(
        v1=SimpleNamespace(refunds=refund_api),
    ))

    refund_dispatch_recovery.resume_refund_dispatches(now, makerspace_id=space.pk)
    refund.refresh_from_db()
    assert payment.refunds.count() == 1
    if provider_state == "absent":
        assert [call[0] for call in refund_api.method_calls] == ["list", "create"]
        assert refund_api.create.call_args.kwargs["options"]["idempotency_key"] == f"payment-refund-{refund.pk}"
        assert (refund.status, refund.external_refund_id) == ("succeeded", "re_recovered")
    elif provider_state == "processed":
        refund_api.list.assert_called_once_with(params={"payment_intent": "pi_pre_0059", "limit": 100})
        refund_api.create.assert_not_called()
        assert (refund.status, refund.external_refund_id) == ("succeeded", "re_existing")
    elif provider_state == "expired_key":
        # backend-B25-r3 F2: never sent again, and one empty list does not release the money.
        refund_api.list.assert_called_once()
        refund_api.create.assert_not_called()
        assert (refund.status, refund.external_refund_id) == ("pending", None)
        later = now + timedelta(days=1)
        refund_dispatch_recovery.resume_refund_dispatches(later, makerspace_id=space.pk)
        refund_dispatch_recovery.resume_refund_dispatches(later + timedelta(hours=2), makerspace_id=space.pk)
        refund.refresh_from_db()
        refund_api.create.assert_not_called()
        assert refund.status == "failed"
        released = AuditLog.objects.get(
            action="payment.refund_failed", target_type="payments.payment", target_id=str(payment.pk))
        assert (released.makerspace_id, released.meta["refund_id"]) == (space.pk, refund.pk)
    else:
        refund_api.create.assert_not_called()
        assert (refund.status, refund.external_refund_id) == ("pending", None)
        refund_api.list.assert_called_once()


@pytest.mark.parametrize("provider_state", ["first_dispatch", "processed", "absent", "second_page_unavailable"])
def test_stripe_refund_recovery_with_more_than_one_page_of_history(monkeypatch, provider_state):
    space, actor = stripe_space("refund-recovery-pages", monkeypatch, [])
    payment = paid_deposit(space, actor, intent="pi_many_refunds")
    prior_attempt = None if provider_state == "first_dispatch" else timezone.now() - timedelta(minutes=10)
    if provider_state == "first_dispatch":
        # Even a full backlog of previously attempted refunds leaves a slot for the first send.
        monkeypatch.setattr(refund_dispatch_recovery, "BATCH_SIZE", 1)
        Refund.objects.create(
            payment=payment, amount=Decimal("1"), currency="usd", provider="stripe", created_by=actor,
            dispatch_requested=True, dispatch_attempted_at=timezone.now() - timedelta(minutes=10),
        )
    refund = Refund.objects.create(
        payment=payment, amount=Decimal("1"), currency="usd", provider="stripe", created_by=actor,
        dispatch_requested=True, dispatch_attempted_at=prior_attempt,
    )
    now = timezone.now()
    history = [{"id": f"re_history_{index}", "metadata": {}, "status": "succeeded"} for index in range(101)]
    if provider_state == "processed":
        history[-1]["metadata"] = {"refund_id": str(refund.pk)}
    refund_api = Mock()
    refund_api.list.side_effect = [
        {"has_more": True, "data": history[:100]},
        TimeoutError("Second page timed out") if provider_state == "second_page_unavailable"
        else {"has_more": False, "data": history[100:]},
    ]

    def create(**kwargs):
        refund.refresh_from_db()
        assert refund.dispatch_attempted_at >= now
        return {"id": "re_dispatched", "status": "succeeded"}

    refund_api.create.side_effect = create
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: SimpleNamespace(
        v1=SimpleNamespace(refunds=refund_api),
    ))
    refund_dispatch_recovery.resume_refund_dispatches(now, makerspace_id=space.pk)
    refund.refresh_from_db()

    if provider_state == "first_dispatch":
        refund_api.list.assert_not_called()
    else:
        params = {"payment_intent": "pi_many_refunds", "limit": 100}
        assert [call.kwargs["params"] for call in refund_api.list.call_args_list] == [
            params, {**params, "starting_after": "re_history_99"},
        ]
    if provider_state in {"first_dispatch", "absent"}:
        refund_api.create.assert_called_once()
        assert refund_api.create.call_args.kwargs["options"]["idempotency_key"] == f"payment-refund-{refund.pk}"
        assert (refund.status, refund.external_refund_id) == ("succeeded", "re_dispatched")
        assert [call[0] for call in refund_api.method_calls] == (
            ["create"] if provider_state == "first_dispatch" else ["list", "list", "create"]
        )
    else:
        refund_api.create.assert_not_called()
        expected = ("succeeded", "re_history_100") if provider_state == "processed" else ("pending", None)
        assert (refund.status, refund.external_refund_id) == expected
        if provider_state == "processed":
            assert refund.dispatch_attempted_at == prior_attempt
        else:
            assert refund.dispatch_attempted_at >= now
            assert AuditLog.objects.get(
                makerspace=space, action="payment.refund_dispatch_blocked", target_id=str(payment.pk),
            ).meta == {"refund_id": refund.pk, "provider": "stripe", "reason": "provider_lookup_unverified"}


def test_razorpay_refund_recovery_finds_the_match_after_the_first_page(monkeypatch):
    from apps.payments.providers.razorpay import RazorpayProvider

    space, actor, payment = _paid_razorpay_deposit("refund-recovery-razorpay-pages")
    now = timezone.now()
    prior_attempt = now - timedelta(minutes=10)
    refund = Refund.objects.create(
        payment=payment, amount=Decimal("1"), currency="inr", provider="razorpay", created_by=actor,
        dispatch_requested=True, dispatch_attempted_at=prior_attempt,
    )
    first_page = [{"id": f"rfnd_history_{index}", "notes": [], "status": "processed"} for index in range(100)]
    match = {"id": "rfnd_recovered", "notes": {"refund_id": str(refund.pk)}, "status": "processed"}
    request = Mock(side_effect=[{"items": first_page}, {"items": [match]}])
    monkeypatch.setattr(RazorpayProvider, "_request", request)

    refund_dispatch_recovery.resume_refund_dispatches(now, makerspace_id=space.pk)
    refund.refresh_from_db()

    path = "/payments/pay_rzp_1/refunds?count=100&skip="
    assert [call.args[1:] for call in request.call_args_list] == [("GET", path + "0"), ("GET", path + "100")]
    assert (refund.status, refund.external_refund_id, refund.dispatch_attempted_at) == (
        "succeeded", "rfnd_recovered", prior_attempt,
    )


def test_cancelled_razorpay_backlog_is_bounded_and_rotates_after_refund_polling(monkeypatch):
    from apps.payments.models import FinanceSweepCursor
    from apps.payments.providers import get_provider

    space, buyer = stripe_space("cancelled-poll-budget", monkeypatch, [])
    now = timezone.now()
    cancelled = Payment.objects.bulk_create([
        Payment(makerspace=space, member=buyer, created_by=buyer, subject_type="event_order", subject_id=index,
                amount=Decimal("10"), currency="usd", status="canceled",
                provider="razorpay", external_order_id=f"order_slow_{index}")
        for index in range(1, 26)
    ])
    payment = paid_deposit(space, buyer)
    refund = Refund.objects.create(payment=payment, amount=Decimal("3"), currency="usd", provider="stripe",
                                   created_by=buyer, external_refund_id="re_waiting")
    calls = []

    def slow_razorpay(_source, verb, path):
        assert verb == "GET"
        calls.append(path)
        # A real timeout here consumes 15 seconds. Count calls so the test does not sleep.
        raise TimeoutError("Retained Razorpay order timed out")

    def stripe_refund(reference):
        calls.append(reference)
        return {"status": "succeeded"}

    from apps.payments import resolution
    original_source = resolution.source_for_payment
    monkeypatch.setattr(resolution, "source_for_payment", lambda row: (
        SimpleNamespace(vendor="razorpay") if row.provider == "razorpay" else original_source(row)
    ))
    monkeypatch.setattr(type(get_provider("razorpay")), "_request",
                        lambda _self, source, method, path: slow_razorpay(source, method, path))
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: SimpleNamespace(
        v1=SimpleNamespace(refunds=SimpleNamespace(retrieve=stripe_refund)),
    ))

    from apps.payments import terminal_rail_poll
    monkeypatch.setattr(terminal_rail_poll, "SWEEP_MAX", 5)  # the rotation is what this test is about
    first = run_gateway_poll(now, makerspace_id=space.pk)
    assert first == {"checkouts": 0, "refunds": 1, "skipped": 0, "failed": 0}
    expected_budget = 5
    first_page = cancelled[:expected_budget]
    assert calls == ["re_waiting", *(f"/orders/{row.external_order_id}/payments" for row in first_page)]
    refund.refresh_from_db()
    assert (refund.status, refund.external_refund_id) == ("succeeded", "re_waiting")
    assert AuditLog.objects.filter(makerspace=space, action="payment.refunded", meta__refund_id=refund.pk).count() == 1
    assert FinanceSweepCursor.objects.get(pk=f"cancelled:{space.pk}").last_id == str(first_page[-1].pk)

    calls.clear()
    second = run_gateway_poll(now + timedelta(minutes=5), makerspace_id=space.pk)
    assert second == {"checkouts": 0, "refunds": 0, "skipped": 0, "failed": 0}
    second_page = cancelled[expected_budget:2 * expected_budget]
    assert calls == [f"/orders/{row.external_order_id}/payments" for row in second_page]
    assert FinanceSweepCursor.objects.get(pk=f"cancelled:{space.pk}").last_id == str(second_page[-1].pk)
