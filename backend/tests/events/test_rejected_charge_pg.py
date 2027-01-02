"""Rejecting a person: no way of doing it leaves a payable charge, and a kept old charge waits for a second acceptance."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.events import services_registration_admission as admission, services_registration_state as states
from apps.events.exceptions import EventInvalidTransition
from apps.events.models import EventRegistration
from apps.makerspaces.member_usage_service import payment_usage
from apps.payments import reconciliation_rail, refund_case_sweeper, stripe_client
from apps.payments.checkout_subject import PaymentSubjectCancelled, require_payable_subject
from apps.payments.models import Payment
from apps.payments.offline_claims import ClaimConflict, submit_claim
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import ticketed_event, verified
from tests.events.programme.admission.test_support import submitted, world  # noqa: F401 (fixture)
from tests.events.ticketing_helpers import signup
from tests.payments.refund_case_helpers import charge

pytestmark = pytest.mark.django_db(transaction=True)


def _waiting(*, approval, capacity=0):
    """A paid event and a person who signed up through the real page but holds no place yet."""
    space, event, staff, ticket = ticketed_event(amount=10, capacity=capacity)
    type(event).objects.filter(pk=event.pk).update(registration_requires_approval=approval)
    if capacity:
        assert signup(event, verified("first-in"), ticket_type_id=ticket.pk).status_code == 201
    person = verified("waits")
    answer = signup(event, person, ticket_type_id=ticket.pk)
    assert answer.status_code == 201, answer.data
    return space, event, staff, EventRegistration.objects.get(member=person)


def _charges(row):
    return list(Payment.objects.filter(subject_type="event_registration", subject_id=row.pk).values_list("status", flat=True))


@pytest.mark.parametrize("bulk", [False, True], ids=["single", "bulk"])
@pytest.mark.parametrize("path", ["approval", "waiting_list"])
def test_a_person_without_a_place_has_no_charge_when_rejected(bulk, path):
    _space, _event, staff, row = _waiting(approval=path == "approval", capacity=0 if path == "approval" else 1)
    assert row.status == ("pending_approval" if path == "approval" else "waitlisted")
    if bulk:
        answer = client_for(staff).post(reverse("admin-bulk-event-registrations", kwargs={"decision": "reject"}),
                                        {"ids": [row.pk]}, format="json")
        assert answer.status_code == 200, answer.data
    else:
        states.reject_registration(row, actor=staff)
    row.refresh_from_db()
    assert row.status == "rejected" and _charges(row) == []


def test_a_confirmed_place_with_its_charge_cannot_be_rejected():
    _space, _event, staff, row = _waiting(approval=True)
    states.approve_registration(row, actor=staff)
    assert _charges(row) == ["pending"]
    with pytest.raises(EventInvalidTransition):
        states.reject_registration(row, actor=staff)


def test_a_programme_rejection_closes_the_charge(world, monkeypatch):  # noqa: F811
    from django.db import transaction

    from apps.encryption.account_write_fence import account_fences

    row = submitted(world).registration
    payment = charge(world.space, world.owner, subject_id=row.pk, status=Payment.Status.PENDING)
    monkeypatch.setattr(admission, "assert_lock_context", lambda _locks: None)
    # The command boundary declares the applicant's account before it locks the event.
    with transaction.atomic(), account_fences((world.owner.pk,), (world.space.pk,)):
        admission.transition_locked(
            application_id=row.hackathon_application.pk, registration_id=row.pk, transition="reject", actor=world.owner,
            reason_code="review_complete", locks=SimpleNamespace(event_id=world.event.pk, account_ids=(world.owner.pk,)))
    payment.refresh_from_db()
    assert payment.status == Payment.Status.CANCELED


@pytest.mark.parametrize("by_sweep", [False, True], ids=["at_once", "sweep"])
def test_rejecting_closes_the_open_payment_page_with_no_transaction_open(monkeypatch, by_sweep):
    space, _event, staff, row = _waiting(approval=True)
    payment = charge(space, row.member, subject_id=row.pk, status=Payment.Status.PENDING, provider="stripe",
                     online_rail="checkout", stripe_checkout_session_id="cs_1", external_order_id="cs_1",
                     stripe_checkout_url="https://pay.test/1", checkout_url="https://pay.test/1")
    in_transaction, answers = [], [False, True] if by_sweep else [True]
    monkeypatch.setattr(reconciliation_rail, "source_for_payment", lambda _payment: object())
    monkeypatch.setattr(stripe_client, "expire_checkout_session", lambda *_: (
        in_transaction.append(connection.in_atomic_block) or answers.pop(0)))

    states.reject_registration(row, actor=staff)
    payment.refresh_from_db()
    assert bool(payment.checkout_url) is by_sweep  # the provider did not confirm: the page is remembered
    if by_sweep:
        refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=space.pk)
        payment.refresh_from_db()

    assert in_transaction == [False] * len(in_transaction) and answers == []
    assert (payment.status, payment.checkout_url, payment.external_order_id) == ("pending", "", None)
    states.reaccept_registration(row, actor=staff)
    payment.refresh_from_db()
    require_payable_subject(payment)  # a new page can be made


def test_a_person_accepted_into_a_full_event_does_not_pay_or_owe_yet():
    space, event, staff, row = _waiting(approval=True)
    payment = charge(space, row.member, subject_id=row.pk, status=Payment.Status.PENDING)
    assert payment_usage(space, row.member)["outstanding_by_currency"] == {"usd": "20.00"}
    states.reject_registration(row, actor=staff)
    type(event).objects.filter(pk=event.pk).update(capacity=1)
    EventRegistration.objects.create(event=event, name="First", email="first@example.test", status="registered")
    states.reaccept_registration(row, actor=staff)

    row.refresh_from_db()
    assert row.status == "waitlisted"
    with pytest.raises(PaymentSubjectCancelled) as refused:
        require_payable_subject(payment)
    assert "waiting list" in str(refused.value.detail["detail"])
    assert payment_usage(space, row.member)["outstanding_by_currency"] == {}


def test_a_kept_charge_waits_unpaid_until_the_person_is_accepted_again(monkeypatch):
    monkeypatch.setattr(refund_case_sweeper, "deploy_watermark", lambda: timezone.now() - timedelta(days=30))
    space, _event, staff, row = _waiting(approval=True)
    payment = charge(space, row.member, subject_id=row.pk, status=Payment.Status.PENDING)  # old data
    states.reject_registration(row, actor=staff)

    refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=space.pk)
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    with pytest.raises(PaymentSubjectCancelled):
        require_payable_subject(payment)
    with pytest.raises(ClaimConflict) as refused:
        submit_claim(payment, claimant=row.member, reference="UTR123456", paid_on=timezone.now().date())
    assert refused.value.detail["code"] == "payment_subject_cancelled"
    listed = client_for(row.member).get(reverse("member-payment-history", kwargs={"makerspace_id": space.pk}))
    [shown] = listed.data["results"] if isinstance(listed.data, dict) else listed.data
    assert "rejected" in shown["not_payable_reason"] and shown["offline_collection"]["claimable"] is False

    states.reaccept_registration(row, actor=staff)

    payment.refresh_from_db()
    require_payable_subject(payment)
    assert (payment.status, payment.amount, _charges(row)) == ("pending", 20, ["pending"])
