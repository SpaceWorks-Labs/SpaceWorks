"""Left, paid late, came back: the renewal's money opens a term or goes back, never both (PostgreSQL)."""
from datetime import timedelta
from threading import Event, Thread

import pytest
from django.db import close_old_connections, connection, connections, transaction
from django.utils import timezone

from apps.makerspaces.membership_admission_payments import sweep_admissions
from apps.makerspaces.membership_renewals import run_membership_renewals
from apps.makerspaces.membership_revocation import revoke_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
from apps.payments.models import Payment, PaymentCaptureFlag, RefundCase
from apps.payments.online_settlement import flag_terminal_capture
from apps.payments.services_refund_decisions import decline_case
from apps.payments.terminal_settlement import handle_stripe_paid_after_terminal
from tests.makerspaces.test_b05_r13_leave_then_decide import _member_who_owes

pytestmark = pytest.mark.django_db(transaction=True)


def _left_with_an_unpaid_renewal():
    """The term ended unpaid, the member left, and the renewal charge was cancelled."""
    space, staff, _person, membership, payment = _member_who_owes("membership_term")
    past = timezone.now() - timedelta(days=1)
    MembershipTerm.objects.filter(membership=membership).update(
        status="expired", starts_at=past - timedelta(days=30), ends_at=past, renewal_payment=payment)
    revoke_membership(staff, membership)
    sweep_admissions()
    payment.refresh_from_db()
    assert payment.status == "canceled"
    return space, staff, membership, payment


def _come_back(membership):
    MakerspaceMembership.objects.filter(pk=membership.pk).update(
        status="active", revoked_at=None, activated_at=timezone.now(), renewal_cancelled_at=None)


def _pay_late(payment, intent="pi_late"):
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        # As the webhook does it: the capture is flagged (which opens the case) before the row is corrected.
        flag_terminal_capture(locked, provider=Payment.Provider.STRIPE, capture_id=intent, event_id=f"evt_{intent}",
                              minor=2000, currency="usd")
        handle_stripe_paid_after_terminal(locked, event_id=f"evt_{intent}", intent_id=intent)


def _in_a_thread(work):
    failures = []

    def run():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
            work()
        except Exception as exc:
            failures.append(exc)
        finally:
            connections.close_all()

    thread = Thread(target=run, daemon=True)
    thread.start()
    return thread, failures


@pytest.mark.parametrize("ended", ["expired", "active"])
def test_late_money_with_an_open_case_opens_no_term(ended):
    space, _staff, membership, payment = _left_with_an_unpaid_renewal()
    _pay_late(payment)
    _come_back(membership)
    MembershipTerm.objects.filter(membership=membership).update(status=ended)

    run_membership_renewals(makerspace_id=space.pk)

    case = RefundCase.objects.get()
    assert (case.status, case.separate_capture, case.due_amount) == ("open", True, payment.amount)
    assert membership.terms.count() == 1


def test_staff_who_keep_the_late_money_give_the_term_even_when_it_was_paid_twice():
    space, staff, membership, payment = _left_with_an_unpaid_renewal()
    _pay_late(payment)
    _come_back(membership)
    decline_case(RefundCase.objects.get(), actor=staff, note="They stay a member.")
    _pay_late(payment, "pi_second")  # flagged as a duplicate, with a case of its own
    assert PaymentCaptureFlag.objects.filter(kind="duplicate").exists()

    run_membership_renewals(makerspace_id=space.pk)
    run_membership_renewals(makerspace_id=space.pk)

    assert membership.terms.count() == 2


def test_money_that_arrives_while_the_renewals_run_opens_no_term():
    space, _staff, membership, payment = _left_with_an_unpaid_renewal()
    _come_back(membership)
    recorded, finish = Event(), Event()

    def pay():
        with transaction.atomic():
            _pay_late(payment)
            recorded.set()
            assert finish.wait(10)

    worker, failures = _in_a_thread(pay)
    try:
        assert recorded.wait(10)
        runner, run_failures = _in_a_thread(lambda: run_membership_renewals(makerspace_id=space.pk))
        runner.join(1)
    finally:
        finish.set()
        worker.join(15)
    runner.join(15)
    assert not failures and not run_failures and not worker.is_alive() and not runner.is_alive()

    run_membership_renewals(makerspace_id=space.pk)
    assert RefundCase.objects.get().status == "open" and membership.terms.count() == 1


def test_the_renewal_waits_for_the_refund_decision_and_follows_it():
    space, staff, membership, payment = _left_with_an_unpaid_renewal()
    _pay_late(payment)
    _come_back(membership)
    MembershipTerm.objects.filter(membership=membership).update(status="active")  # listed whatever the case says
    decided, finish = Event(), Event()

    def decline():
        with transaction.atomic():
            decline_case(RefundCase.objects.get(), actor=staff, note="They stay a member.")
            decided.set()
            assert finish.wait(10)

    worker, failures = _in_a_thread(decline)
    try:
        assert decided.wait(10)
        runner, run_failures = _in_a_thread(lambda: run_membership_renewals(makerspace_id=space.pk))
        runner.join(1)
        assert runner.is_alive(), "it must wait for the decision"
        assert membership.terms.count() == 1
    finally:
        finish.set()
        worker.join(15)
    runner.join(15)
    assert not failures and not run_failures and not runner.is_alive()
    assert RefundCase.objects.get().status == "declined" and membership.terms.count() == 2
