"""A refund step after a cancellation or a rejection that failed is done by the refund sweep, once (N2)."""
from datetime import timedelta
from decimal import Decimal
from threading import Event as Flag

import pytest
from django.apps import apps
from django.db import close_old_connections, connection, connections
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import orders_give_back, orders_refunds, refund_sweep, services_registration_state as states
from apps.events.models import Event, EventOrder, EventOrderDue, EventRegistration
from apps.events.orders_errors import OrderRefused
from apps.makerspaces.migration_support.duplicate_places import open_refund_cases
from apps.payments import refund_case_sweeper, refund_step_notice
from apps.payments.models import Payment, RefundCase, RefundPolicy
from apps.payments.services_refund_decisions import approve_case, decline_case
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified
from tests.payments.refund_case_helpers import charge, policy, receipt
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _installed_long_ago(monkeypatch):
    monkeypatch.setattr(refund_case_sweeper, "deploy_watermark", lambda: timezone.now() - timedelta(days=30))


def _full_refund_policy(space):
    """Without a policy a cancellation owes nothing by itself; this one owes the whole price until the start."""
    policy(space, full=0, partial=0)


@pytest.fixture
def paid_place():
    buyer = verified("sweep-buyer")
    space, event, staff, ticket = ticketed_event(amount=10)
    _full_refund_policy(space)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = EventOrder.objects.get()
    settle_offline(order_payment(order), staff)
    return space, event, staff, order, EventRegistration.objects.get()


@pytest.fixture
def broken_step():
    """The step after the commit fails while this is on."""
    patch = pytest.MonkeyPatch()
    real = orders_refunds.refund_step
    patch.setattr(orders_refunds, "refund_step", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    yield lambda: patch.setattr(orders_refunds, "refund_step", real)
    patch.undo()


def _sweep(space):
    return refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=space.pk)


def test_a_cancelled_place_gets_its_case_once(paid_place, broken_step):
    space, _event, staff, order, registration = paid_place
    states.cancel_registration(registration, actor=staff)
    assert not RefundCase.objects.exists() and order.seats.get().status == "claimed"
    broken_step()

    _sweep(space)
    _sweep(space)

    assert order.seats.get().status == "void"
    assert (RefundCase.objects.get().due_amount, EventOrderDue.objects.count()) == (Decimal("10"), 1)


def test_a_rejected_place_is_owed_its_money(paid_place):
    _space, _event, staff, order, registration = paid_place
    EventRegistration.objects.filter(pk=registration.pk).update(status="pending_approval")

    states.reject_registration(registration, actor=staff)

    assert (order.seats.get().status, RefundCase.objects.get().due_amount) == ("void", Decimal("10"))
    with pytest.raises(OrderRefused) as refused:
        states.reaccept_registration(registration, actor=staff)
    assert refused.value.detail["code"] == "place_refunded"


def test_without_a_refund_policy_a_rejected_place_ends_and_opens_one_full_case(paid_place):
    space, _event, staff, order, registration = paid_place
    RefundPolicy.objects.filter(makerspace=space).delete()
    EventRegistration.objects.filter(pk=registration.pk).update(status="pending_approval")

    states.reject_registration(registration, actor=staff)
    _sweep(space)
    _sweep(space)

    case = RefundCase.objects.get()
    assert (order.seats.get().status, case.due_amount, case.status) == ("void", Decimal("10"), "open")
    assert case.policy_snapshot["shares"][0]["rule"] == "space_ended_no_policy"


def test_a_rejected_place_whose_step_failed_gets_its_case_from_the_sweep(paid_place, broken_step):
    space, _event, staff, order, registration = paid_place
    EventRegistration.objects.filter(pk=registration.pk).update(status="pending_approval")
    states.reject_registration(registration, actor=staff)
    broken_step()

    _sweep(space)
    _sweep(space)

    assert (order.seats.get().status, RefundCase.objects.get().due_amount) == ("void", Decimal("10"))


@pytest.mark.parametrize("answer", ["declined", "reduced", "paid out"])
def test_the_case_the_upgrade_opens_is_the_only_one_after_staff_answer_it(answer):
    """events.0043 cancelled the second paid place; payments.0067 asks staff once, whatever they say."""
    space, event, staff, _ticket = ticketed_event(amount=0)
    _full_refund_policy(space)  # the refund policy alone would offer this money too
    member = verified("paid-twice")
    rows = [EventRegistration.objects.create(
        event=event, member=member, name="Guest", email=member.email, phone="+919999999999", status=status,
        cancelled_at=cancelled) for status, cancelled in (("attended", None), ("cancelled", timezone.now()))]
    for row in rows:
        charge(space, member, subject_id=row.pk)  # paid offline
    with connection.cursor() as cursor:
        open_refund_cases(apps, cursor)
    case = RefundCase.objects.get()
    if answer == "declined":
        decline_case(case, actor=staff, note="kept by agreement")
    else:
        approve_case(case, actor=staff, receipt=receipt(), note="agreed",
                     amount=Decimal("5") if answer == "reduced" else None)

    _sweep(space)
    _sweep(space)

    assert RefundCase.objects.get().pk == case.pk


def test_accepting_again_takes_the_offered_refund_back():
    space, event, staff, _ticket = ticketed_event(amount=0)
    _full_refund_policy(space)
    member = verified("own-charge")
    registration = EventRegistration.objects.create(
        event=event, member=member, name="Guest", email=member.email, phone="+919999999999", status="pending_approval")
    payment = charge(space, member, subject_id=registration.pk)

    states.reject_registration(registration, actor=staff)
    case = RefundCase.objects.get(payment=payment)
    assert (case.status, case.due_amount) == ("open", Decimal("20"))

    states.reaccept_registration(registration, actor=staff)
    case.refresh_from_db()
    assert case.status == "void"

    states.cancel_registration(registration, actor=staff)  # and a real cancellation is offered again
    assert RefundCase.objects.get(payment=payment, status="open").due_amount == Decimal("20")


def test_a_declined_refund_of_a_rejection_does_not_hide_a_later_cancellation():
    """T1: the declined case answered the rejection, and staff took that back."""
    space, event, staff, _ticket = ticketed_event(amount=0)
    _full_refund_policy(space)
    member = verified("declined-then-back")
    registration = EventRegistration.objects.create(
        event=event, member=member, name="Guest", email=member.email, phone="+919999999999", status="pending_approval")
    payment = charge(space, member, subject_id=registration.pk)
    states.reject_registration(registration, actor=staff)
    decline_case(RefundCase.objects.get(payment=payment), actor=staff, note="No refund for this one")
    states.reaccept_registration(registration, actor=staff)

    states.cancel_registration(registration, actor=staff)
    offered = RefundCase.objects.get(payment=payment, status="open")
    assert offered.due_amount == Decimal("20")

    decline_case(offered, actor=staff, note="Still no refund")  # this cancellation stands: it is not asked again
    _sweep(space)
    assert not RefundCase.objects.filter(payment=payment, status="open").exists()


def test_an_open_charge_of_a_rejected_person_stays_for_a_second_acceptance():
    space, event, staff, _ticket = ticketed_event(amount=0)
    member = verified("open-charge")
    registration = EventRegistration.objects.create(
        event=event, member=member, name="Guest", email=member.email, phone="+919999999999", status="pending_approval")
    payment = charge(space, member, subject_id=registration.pk, status=Payment.Status.PENDING)
    states.reject_registration(registration, actor=staff)
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING


@pytest.mark.parametrize("paid", [True, False])
def test_orders_of_a_cancelled_event_are_finished_by_the_sweep(paid):
    buyer = verified("event-buyer")
    space, event, staff, ticket = ticketed_event(amount=10)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = EventOrder.objects.get()
    if paid:
        settle_offline(order_payment(order), staff)
    # The hook never ran: the worker stopped right after the commit.
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED, updated_at=timezone.now())

    _sweep(space)
    _sweep(space)

    order.refresh_from_db()
    if paid:
        assert RefundCase.objects.get().due_amount == Decimal("10")
        assert EventOrderDue.objects.get().kind == EventOrderDue.Kind.EVENT_CANCELLED
    else:
        assert order.status == EventOrder.Status.CANCELLED
        assert order_payment(order).status == Payment.Status.CANCELED and not RefundCase.objects.exists()


def test_one_failing_order_does_not_stop_the_others(monkeypatch):
    space, event, staff, ticket = ticketed_event(amount=10)
    for name in ("first", "second"):
        assert place(verified(name), event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    first, second = EventOrder.objects.order_by("pk")
    for order in (first, second):
        settle_offline(order_payment(order), staff)
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED, updated_at=timezone.now())
    real = orders_refunds.order_of_cancelled_event
    monkeypatch.setattr(orders_refunds, "order_of_cancelled_event", lambda pk, *, actor: (
        real(pk, actor=actor) if pk != first.pk else (_ for _ in ()).throw(RuntimeError("boom"))))

    event.refresh_from_db()
    orders_refunds.after_event_charges(event, staff)
    assert list(EventOrderDue.objects.values_list("order_id", flat=True)) == [second.pk]

    _sweep(space)
    assert not AuditLog.objects.filter(action="payment.refund_step_failed").exists()  # once can be a short fault
    _sweep(space)
    _sweep(space)
    told = AuditLog.objects.get(action="payment.refund_step_failed")
    assert told.target_id == str(order_payment(first).pk)
    monkeypatch.setattr(orders_refunds, "order_of_cancelled_event", real)
    _sweep(space)
    assert EventOrderDue.objects.count() == 2


def test_a_failing_step_of_a_pass_names_one_of_its_orders(paid_place):
    """T2: without a charge the notice has nowhere to go."""
    space, event, _staff, order, _registration = paid_place
    EventOrder.objects.filter(pk=order.pk).update(kind=EventOrder.Kind.PASS)
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED, updated_at=timezone.now())
    [(found, step, subject)] = refund_sweep.passes(space, since=timezone.now() - timedelta(days=1))
    assert (found.pk, step, subject) == (event.pk, {}, ("event_order", order.pk))


def test_a_free_registration_with_a_paid_change_is_told_on_the_change(paid_place):
    space, _event, _staff, order, registration = paid_place
    EventOrder.objects.filter(pk=order.pk).update(kind=EventOrder.Kind.TYPE_CHANGE, source_registration=registration)
    for _hour in range(2):
        refund_step_notice.step_failed(space, registration_id=registration.pk)
    assert AuditLog.objects.get(action="payment.refund_step_failed").target_id == str(order_payment(order).pk)


def _on_its_own_connection(work):
    close_old_connections()
    try:
        return work()
    finally:
        connections.close_all()


@pytest.mark.parametrize("first", ["sweep", "person"])
def test_the_sweep_and_a_persons_step_together_open_one_case(first, paid_place, broken_step, monkeypatch):
    space, event, staff, _order, registration = paid_place
    states.cancel_registration(registration, actor=staff)
    broken_step()
    reached, go_on, real = Flag(), Flag(), orders_give_back.cancelled_place

    def pausing(*args, **kwargs):
        reached.set()
        assert go_on.wait(timeout=10)
        return real(*args, **kwargs)

    monkeypatch.setattr(orders_give_back, "cancelled_place", pausing)
    jobs = {"sweep": lambda: _sweep(space),
            "person": lambda: orders_refunds.refund_step(event, staff, registration_id=registration.pk)}
    second = next(name for name in jobs if name != first)
    with ThreadPoolExecutor(max_workers=2) as pool:
        leading = pool.submit(_on_its_own_connection, jobs[first])
        try:
            assert reached.wait(timeout=10)
            following = pool.submit(_on_its_own_connection, jobs[second])
        finally:
            go_on.set()
        leading.result(timeout=20), following.result(timeout=20)

    assert (RefundCase.objects.get().due_amount, EventOrderDue.objects.count()) == (Decimal("10"), 1)
