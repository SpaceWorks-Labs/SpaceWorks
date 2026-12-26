"""Every way the space takes a paid place away without a refund policy opens one full case (decision 2396)."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import record
from apps.encryption.account_write_fence import account_fences
from apps.events import attendance_confirmation, orders_cancel, services
from apps.events import services_registration_admission as admission, services_registration_state as states
from apps.events.models import EventOrder, EventRegistration
from apps.payments import refund_case_sweeper
from apps.payments.models import Refund, RefundCase
from apps.payments.services_refund_cases import open_due_case
from apps.payments.services_refund_decisions import approve_case, decline_case
from tests.events.collab_helpers import client_for, make_member
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified
from tests.events.programme.admission.test_support import submitted, world  # noqa: F401 (fixture)
from tests.l21a_local.test_attendance_and_reaccept import ask, world as attendance_world
from tests.payments.refund_case_helpers import charge, policy, receipt

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _installed_long_ago(monkeypatch):
    monkeypatch.setattr(refund_case_sweeper, "deploy_watermark", lambda: timezone.now() - timedelta(days=30))


def _paid(*, status="registered"):
    """A person with a paid place of their own (20) in a space without a refund policy."""
    space, event, staff, _ticket = ticketed_event(amount=0)
    person = verified("pays-own")
    row = EventRegistration.objects.create(event=event, member=person, name="Guest", email=person.email,
                                           phone="+919999999999", status=status)
    return space, event, staff, row, charge(space, person, subject_id=row.pk)


def _sweep_twice(space):
    for _ in range(2):
        refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=space.pk)


def _bulk(decision, staff, row):
    answer = client_for(staff).post(reverse("admin-bulk-event-registrations", kwargs={"decision": decision}),
                                    {"ids": [row.pk]}, format="json")
    assert answer.status_code == 200, answer.data


WAYS = {
    "rejected": ("pending_approval", lambda staff, row: states.reject_registration(row, actor=staff)),
    "rejected in bulk": ("pending_approval", lambda staff, row: _bulk("reject", staff, row)),
    "cancelled by staff": ("registered", lambda staff, row: states.cancel_registration(row, actor=staff)),
    "event cancelled": ("registered", lambda staff, row: services.cancel(row.event, actor=staff)),
}


@pytest.mark.parametrize("way", WAYS)
def test_the_space_ends_a_paid_place_and_offers_everything_once(way):
    status, act = WAYS[way]
    space, _event, staff, row, payment = _paid(status=status)
    act(staff, row)
    _sweep_twice(space)
    case = RefundCase.objects.get()
    assert (case.payment_id, case.status, case.due_amount) == (payment.pk, "open", Decimal("20.00"))
    assert not Refund.objects.exists()  # offered, never paid by itself
    listed = client_for(staff).get(reverse("refund-case-list", kwargs={"makerspace_id": space.pk}))
    assert [found["id"] for found in listed.data["results"]] == [case.pk]


def test_a_person_who_cancels_is_offered_nothing_without_a_policy():
    space, _event, _staff, row, _payment = _paid()
    states.cancel_registration(row, actor=row.member, member_cancel=True)
    _sweep_twice(space)
    assert not RefundCase.objects.exists()


def test_the_policy_still_decides_when_there_is_one():
    space, _event, staff, row, _payment = _paid()
    policy(space, full=10**6, partial=0, percent=25)
    states.cancel_registration(row, actor=staff)
    assert RefundCase.objects.get().due_amount == Decimal("5.00")


@pytest.mark.parametrize("with_policy", [False, True])
def test_a_rejection_from_before_the_update_opens_a_case_only_under_a_policy(with_policy):
    """The old entry has no mark: staff may have settled that place outside the app."""
    space, event, staff, row, _payment = _paid(status="rejected")
    if with_policy:
        policy(space, full=0, partial=0)
    record(staff, "event.registration_rejected", makerspace=space, target=row, meta={
        "registration_id": row.pk, "old_status": "pending_approval", "new_status": "rejected"})
    _sweep_twice(space)
    assert RefundCase.objects.count() == int(with_policy)


def test_a_declined_case_is_not_asked_again():
    space, _event, staff, row, _payment = _paid()
    states.cancel_registration(row, actor=staff)
    decline_case(RefundCase.objects.get(), actor=staff, note="Agreed with the guest")
    _sweep_twice(space)
    assert RefundCase.objects.get().status == "declined"


@pytest.fixture
def group():
    """Two tickets for 10 each on one paid order; the buyer holds one of them."""
    buyer = verified("group-buyer")
    space, event, staff, ticket = ticketed_event(amount=10)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 2}]).status_code == 201
    order = EventOrder.objects.get()
    settle_offline(order_payment(order), staff)
    return space, event, staff, order, EventRegistration.objects.get()


@pytest.mark.parametrize("by_staff", [True, False])
def test_one_ticket_of_a_group_order_is_offered_its_own_price(group, by_staff):
    space, _event, staff, order, row = group
    states.cancel_registration(row, actor=staff if by_staff else row.member, member_cancel=not by_staff)
    _sweep_twice(space)
    assert order.seats.get(registration=row).status == "void"
    assert list(RefundCase.objects.values_list("due_amount", flat=True)) == ([Decimal("10")] if by_staff else [])


def test_a_ticket_taken_away_before_its_event_is_cancelled_stays_in_one_case(group):
    space, event, staff, _order, row = group
    states.cancel_registration(row, actor=staff)
    services.cancel(event, actor=staff)
    _sweep_twice(space)
    assert RefundCase.objects.get().due_amount == Decimal("20")


def test_tickets_ended_by_an_approved_refund_offer_nothing_more():
    space, _event, staff, row, payment = _paid()
    case = open_due_case(payment, reason_code="event_cancelled", actor=staff)
    approve_case(case, actor=staff, receipt=receipt(), note="agreed", amount=Decimal("5"))
    orders_cancel.cancel_tickets_for_refund(payment, actor=staff)
    _sweep_twice(space)
    row.refresh_from_db()
    assert row.status == "cancelled" and RefundCase.objects.get().pk == case.pk


def test_the_persons_no_to_attendance_offers_nothing_without_a_policy(django_capture_on_commit_callbacks):
    space, event, staff = attendance_world("no-without-policy", free_on_no=True)
    person = make_member(space, "says-no")
    row = EventRegistration.objects.create(event=event, member=person, name="Guest", email=person.email,
                                           phone="+919999999999", status="registered")
    charge(space, person, subject_id=row.pk)
    ask(event, staff, [person], django_capture_on_commit_callbacks)
    attendance_confirmation.reply(row, actor=person, answer="no")  # cancels in the name of the system
    _sweep_twice(space)
    row.refresh_from_db()
    assert row.status == "cancelled" and not RefundCase.objects.exists()


@pytest.mark.parametrize(("ended_by", "transition", "policy_percent", "due"), [
    ("space", "cancel", None, "20.00"), ("event", "event_cancel", None, "20.00"), (None, "cancel", None, None),
    ("event", "event_cancel", 25, "20.00"),  # a cancelled event is owed in full, whatever the policy says
    ("space", "cancel", 25, "5.00"),
])
def test_a_programme_place_follows_the_same_rule(world, monkeypatch, ended_by, transition, policy_percent, due):  # noqa: F811
    row = submitted(world).registration
    EventRegistration.objects.filter(pk=row.pk).update(status="registered")
    charge(world.space, world.owner, subject_id=row.pk)
    if policy_percent:
        policy(world.space, full=10**7, partial=0, percent=policy_percent)
    monkeypatch.setattr(admission, "assert_lock_context", lambda _locks: None)
    with transaction.atomic(), account_fences((world.owner.pk,), (world.space.pk,)):
        admission.transition_locked(
            application_id=row.hackathon_application.pk, registration_id=row.pk, transition=transition,
            actor=world.owner, reason_code="any", ended_by=ended_by,
            locks=SimpleNamespace(event_id=world.event.pk, account_ids=(world.owner.pk,)))
    assert list(RefundCase.objects.values_list("due_amount", flat=True)) == ([Decimal(due)] if due else [])
