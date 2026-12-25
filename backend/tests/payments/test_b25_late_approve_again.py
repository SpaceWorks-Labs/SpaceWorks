"""backend-B25-r6 F3: a case whose refund was released, then paid late, cannot be paid a second time.

The real services run end to end; only the provider is replaced."""
import threading
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.db.models import F

from apps.audit.models import AuditLog
from apps.payments import services_refund_cases
from apps.payments.exceptions_refunds import RefundCaseConflict
from apps.payments.models import PaymentDocument, Refund, RefundCase
from apps.payments.refund_policy import refundable_balance
from apps.payments.services_refund_decisions import approve_case
from apps.payments.services_refund_partial import add_due_share
from apps.payments.services_refund_webhooks import apply_stripe_refund_event
from apps.payments.services_refunds import dispatch_refund
from apps.payments_rail import provider_poll
from tests.payments.test_refunds import FakeStripe, paid_deposit, stripe_space

pytestmark = pytest.mark.django_db(transaction=True)


def _released(slug, monkeypatch, then=()):
    """Charge 100.00, case 40.00, approved, the provider silent, released the real way."""
    space, actor = stripe_space(slug, monkeypatch, [TimeoutError("timed out"), *then])
    monkeypatch.setattr(provider_poll, "find_refund", lambda *_args, **_kwargs: None)
    notices = []
    real_notify = services_refund_cases._notify
    monkeypatch.setattr(services_refund_cases, "_notify",
                        lambda case, event: (notices.append(event), real_notify(case, event)))
    payment = paid_deposit(space, actor, intent="pi_late", amount="100.00")
    case = add_due_share(payment, amount=Decimal("40.00"),
                         reason_code=RefundCase.ReasonCode.LOAN_NOT_COLLECTED, actor=actor)
    approve_case(case, actor=actor)
    case.refresh_from_db()
    refund = case.refund
    assert (case.status, refund.status, Refund.objects.count()) == ("approved", "pending", 1)

    Refund.objects.filter(pk=refund.pk).update(
        first_sent_at=F("first_sent_at") - timedelta(hours=24), last_sent_at=F("last_sent_at") - timedelta(hours=24),
        dispatch_attempted_at=F("dispatch_attempted_at") - timedelta(hours=24))
    dispatch_refund(refund, actor=actor)
    Refund.objects.filter(pk=refund.pk).update(
        not_found_at=F("not_found_at") - timedelta(hours=2),
        dispatch_attempted_at=F("dispatch_attempted_at") - timedelta(hours=2))
    dispatch_refund(refund, actor=actor)

    refund.refresh_from_db()
    case.refresh_from_db()
    assert (refund.status, case.status, refundable_balance(payment)) == ("failed", "approval_failed", Decimal("100"))
    return space, actor, payment, case, refund, notices


def _late(space, payment, refund, event_id="evt_late"):
    apply_stripe_refund_event(space, {"id": event_id, "type": "refund.updated", "data": {"object": {
        "id": "re_late", "payment_intent": "pi_late", "status": "succeeded", "amount": 4000,
        "metadata": {"refund_id": str(refund.pk), "payment_id": str(payment.pk)}}}}, provider=payment.stripe_provider)


def _flags():
    return list(AuditLog.objects.filter(action="payment.refund_duplicate").values_list("meta", flat=True))


def test_after_the_late_success_the_case_cannot_be_approved_again(monkeypatch):
    space, actor, payment, case, refund, notices = _released("b25-again-after", monkeypatch)

    _late(space, payment, refund)

    case.refresh_from_db()
    refund.refresh_from_db()
    assert (refund.status, case.status, case.refund_id) == ("succeeded", "approved", refund.pk)
    assert refundable_balance(payment) == Decimal("60")
    assert PaymentDocument.objects.filter(payment=payment, kind="credit_note").count() == 1
    assert notices.count("refund_request_approved") == 1
    before = AuditLog.objects.count()

    _late(space, payment, refund, "evt_late_again")

    assert (AuditLog.objects.count(), notices.count("refund_request_approved")) == (before, 1)
    calls = len(FakeStripe.calls)
    for amount in (None, Decimal("40.00")):
        with pytest.raises(RefundCaseConflict) as refused:
            approve_case(case, actor=actor, amount=amount)
        assert refused.value.detail["code"] == "refund_case_closed"
    assert (Refund.objects.count(), len(FakeStripe.calls)) == (1, calls)


def test_approved_again_before_the_late_success_is_flagged_against_the_case(monkeypatch):
    space, actor, payment, case, refund, _ = _released(
        "b25-again-before", monkeypatch, [{"id": "re_2", "status": "succeeded"}])
    approve_case(case, actor=actor)

    _late(space, payment, refund)

    case.refresh_from_db()
    assert (Refund.objects.count(), refundable_balance(payment), case.status) == (2, Decimal("20"), "approved")
    assert [meta.get("case_id") for meta in _flags()] == [case.pk]


def test_the_late_success_and_an_approval_at_once_never_pay_twice_unflagged(monkeypatch):
    space, actor, payment, case, refund, _ = _released(
        "b25-again-race", monkeypatch, [{"id": "re_2", "status": "succeeded"}])
    barrier, errors = threading.Barrier(2), []

    def run(step):
        try:
            barrier.wait(timeout=10)
            step()
        except RefundCaseConflict:
            pass
        except Exception as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(step,)) for step in (
        lambda: _late(space, payment, refund), lambda: approve_case(case, actor=actor))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not errors
    assert Refund.objects.count() == 1 or len(_flags()) == 1
