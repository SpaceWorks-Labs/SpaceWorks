"""B14 r2 F1 and F9 (decision 2268): a page left open on a settled charge is closed until the
provider confirms it, money found on it is flagged, and no request waits for more than one page."""
from datetime import timedelta
from itertools import count

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments import gateway_poll, reconciliation, reconciliation_rail
from apps.payments.models import Payment
from apps.payments import terminal_rail_poll
from apps.payments_rail import provider_poll
from tests.payments import test_refunds
from tests.payments.test_refunds import stripe_space

pytestmark = pytest.mark.django_db
INTENTS = count(1)


def paid_deposit(space, staff, *, status, provider=None):
    """Every charge has its own provider intent, as the unique index asks."""
    return test_refunds.paid_deposit(space, staff, status=status, intent=f"pi_settled_{next(INTENTS)}",
                                     provider=provider)


def open_page(payment, name):
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id=name, provider=Payment.Provider.STRIPE)
    payment.refresh_from_db()
    return payment


def settle_offline(space, staff, *payments):
    return reconciliation.reconcile_payments(
        actor=staff, makerspace_id=space.pk, payment_ids=[row.pk for row in payments],
        target_status=Payment.Status.PAID_OFFLINE,
        settlement={"method": "cash", "reference": "desk", "received_at": timezone.now()})


def charge(slug, monkeypatch, django_capture_on_commit_callbacks, seen):
    space, staff = stripe_space(slug, monkeypatch, [])
    payment = open_page(paid_deposit(space, staff, status=Payment.Status.PENDING), f"cs_{slug}")

    def failing_close(row, **_):
        seen.append("close")
        raise RuntimeError("provider down")

    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort", failing_close)
    monkeypatch.setattr(reconciliation, "resume_admission_after_settlement", lambda row: seen.append("resume"))
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(space, staff, payment)
    return space, payment


def closures(payment):
    return AuditLog.objects.filter(action="payment.checkout_abandoned", target_id=str(payment.pk)).count()


def test_a_failed_close_loses_nothing_and_is_tried_again(monkeypatch, django_capture_on_commit_callbacks):
    seen = []
    space, payment = charge("retry-close", monkeypatch, django_capture_on_commit_callbacks, seen)
    assert seen == ["resume", "close"]
    monkeypatch.setattr(provider_poll, "poll_checkout", lambda *a: provider_poll.PolledCapture(False))
    monkeypatch.setattr(reconciliation_rail, "_expire_checkout_best_effort",
                        lambda row, **_: seen.append(("retry", connection.savepoint_ids)) or True)

    gateway_poll.run_gateway_poll(makerspace_id=space.pk)
    gateway_poll.run_gateway_poll(makerspace_id=space.pk)

    assert [item[0] for item in seen[2:]] == ["retry"]  # confirmed once, then left alone
    assert closures(payment) == 1


def test_money_taken_on_the_open_page_is_flagged_without_a_webhook(monkeypatch,
                                                                    django_capture_on_commit_callbacks):
    space, payment = charge("paid-twice", monkeypatch, django_capture_on_commit_callbacks, [])
    monkeypatch.setattr(provider_poll, "poll_checkout", lambda *a: provider_poll.PolledCapture(
        True, "pi_late", 1000, "usd"))

    gateway_poll.run_gateway_poll(makerspace_id=space.pk)
    gateway_poll.run_gateway_poll(makerspace_id=space.pk)

    payment.refresh_from_db()
    assert payment.status == Payment.Status.PAID_OFFLINE
    assert [flag.kind for flag in payment.capture_flags.all()] == ["duplicate"]
    assert AuditLog.objects.filter(action="payment.double_paid_refund_required", makerspace=space).count() == 1
    assert closures(payment) == 1


def test_a_batch_tries_one_page_in_the_request(monkeypatch, django_capture_on_commit_callbacks):
    space, staff = stripe_space("batch-close", monkeypatch, [])
    rows = [open_page(paid_deposit(space, staff, status=Payment.Status.PENDING), f"cs_batch{n}") for n in (1, 2)]
    tried = []
    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort", lambda row, **_: tried.append(row.pk) or True)

    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(space, staff, *rows)

    assert len(tried) == 1
    # The provider confirmed that close, so the page needs no sweep turn any more (r4 F3).
    assert list(gateway_poll.settled_attempts([space])) == [row for row in rows if row.pk not in tried]


@pytest.mark.django_db(transaction=True)
def test_cancelling_two_charges_never_calls_the_provider_in_a_transaction(monkeypatch):
    space, staff = stripe_space("cancel-two", monkeypatch, [])
    rows = [open_page(paid_deposit(space, staff, status=Payment.Status.PENDING), f"cs_two{n}")
            for n in (1, 2)]
    in_transaction, tried = [], []
    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort",
                        lambda row, **_: tried.append(row.pk) or in_transaction.append(connection.in_atomic_block)
                        or True)

    with transaction.atomic():
        for row in rows:
            reconciliation.cancel_pending(makerspace=space, subject_type=row.subject_type,
                                          subject_id=row.subject_id, actor=staff)
        assert in_transaction == []

    assert in_transaction == [False]  # one in the request, the other from the poll
    # The one confirmed in the request is finished (r4 F3); only the other waits for the poll.
    assert list(gateway_poll.settled_attempts([space])) == [row for row in rows if row.pk not in tried]


def test_old_native_orders_do_not_hold_up_a_page_left_open_today(monkeypatch):
    space, staff = stripe_space("fair-turns", monkeypatch, [])
    old = [paid_deposit(space, staff, status=Payment.Status.WAIVED, provider=Payment.Provider.RAZORPAY)
           for _ in range(7)]
    for n, row in enumerate(old):
        Payment.objects.filter(pk=row.pk).update(
            external_order_id=f"order_old{n}",
            updated_at=timezone.now() - timedelta(days=30))
    fresh = open_page(paid_deposit(space, staff, status=Payment.Status.WAIVED), "cs_fresh")
    asked = []
    monkeypatch.setattr(gateway_poll, "_poll_attempt", lambda row, now: asked.append(row.pk) or False)
    # A sweep now goes on past one page (r4 F3); one page's worth shows whose turn comes first.
    monkeypatch.setattr(terminal_rail_poll, "SWEEP_MAX", 5)

    gateway_poll.run_gateway_poll(makerspace_id=space.pk)

    assert fresh.pk in asked and len(asked) == 5


def test_a_close_confirmed_in_the_request_needs_no_sweep_turn(monkeypatch, django_capture_on_commit_callbacks):
    space, staff = stripe_space("confirmed-close", monkeypatch, [])
    payment = open_page(paid_deposit(space, staff, status=Payment.Status.PENDING), "cs_confirmed")
    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort", lambda row, **_: True)

    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(space, staff, payment)

    assert not gateway_poll.settled_attempts([space]).exists()


def test_a_page_without_credentials_is_audited_once_for_the_space(monkeypatch):
    space, staff = stripe_space("no-credentials", monkeypatch, [])
    payment = open_page(paid_deposit(space, staff, status=Payment.Status.WAIVED), "cs_blind")
    other = open_page(paid_deposit(space, staff, status=Payment.Status.WAIVED), "cs_blind2")
    monkeypatch.setattr("apps.payments.resolution.source_for_payment", lambda row: None)

    gateway_poll.run_gateway_poll(makerspace_id=space.pk)
    gateway_poll.run_gateway_poll(makerspace_id=space.pk)

    # One notice per space with the number of pages (r5 F4), not one per charge.
    notice = AuditLog.objects.get(action="payment.checkout_unverifiable", makerspace=space)
    assert notice.meta["count"] == 2 and notice.target_id in {str(payment.pk), str(other.pk)}
