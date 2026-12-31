"""The kept charge of a person without a place is not payable until they have one. No database."""
from types import SimpleNamespace as NS

import pytest

from apps.events.models import EventRegistration
from apps.payments import checkout_coordination, checkout_subject, outstanding, payment_rows_l5, reminders
from apps.payments.models import Payment
from apps.payments.serializers import MemberPaymentSerializer

SPACE = NS(pk=1, slug="lab")


class _Rows:
    """Registrations as the database would answer: `status` is the one registration's state now."""

    def __init__(self, state, wanted=None):
        self.state, self.wanted = state, wanted

    def filter(self, *conditions, **kwargs):
        if conditions:  # the cancelled ones: `Q(event cancelled) | Q(status cancelled)`
            return _Rows(self.state, ("cancelled",))
        return _Rows(self.state, kwargs.get("status__in", self.wanted))

    def _found(self):
        return [5] if self.wanted and self.state.status in self.wanted else []

    def values_list(self, *fields, **_k):
        return [(5, self.state.status)] if len(fields) == 2 and self._found() else self._found()

    def exists(self):
        return bool(self._found())


@pytest.fixture
def registration(monkeypatch):
    state = NS(status="rejected")
    monkeypatch.setattr(EventRegistration, "objects", _Rows(state))
    monkeypatch.setattr(checkout_subject, "_for_ended_memberships", lambda _payments: set())
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: False)
    return state


def _charge(**values):
    return Payment(**{"pk": 8, "makerspace_id": 1, "subject_type": Payment.SubjectType.EVENT_REGISTRATION, "subject_id": 5,
                      "status": Payment.Status.PENDING, "amount": "20.00", "currency": "usd", **values})


@pytest.mark.parametrize(("status", "said"), [("rejected", "rejected"), ("waitlisted", "waiting list")])
def test_checkout_is_refused_without_a_place_and_open_again_with_one(registration, status, said):
    registration.status = status
    charge = _charge()
    with pytest.raises(checkout_subject.PaymentSubjectCancelled) as refused:
        checkout_subject.require_payable_subject(charge)
    assert said in str(refused.value.detail["detail"])
    assert refused.value.detail["code"] == "payment_subject_cancelled"
    assert checkout_subject.cancelled_pending_payment_ids([charge]) == {8}
    registration.status = "registered"
    checkout_subject.require_payable_subject(charge)
    assert checkout_subject.cancelled_pending_payment_ids([charge]) == set()


def test_the_sweep_does_not_find_it_among_the_charges_it_cancels(registration):
    assert not checkout_subject.cancelled_registrations(1).exists()
    registration.status = "cancelled"
    assert checkout_subject.cancelled_registrations(1).exists()


def test_the_payment_reminder_stops_and_comes_back(registration, monkeypatch):
    charge = _charge()
    asked = []
    monkeypatch.setattr(reminders, "_eligible", lambda _space: True)
    monkeypatch.setattr(reminders, "_payments", lambda _space: NS(filter=lambda **_: NS(first=lambda: charge)))
    monkeypatch.setattr(reminders, "_steps", lambda *_: asked.append(1) or (None, ()))
    monkeypatch.setattr(reminders, "_days", lambda _space: (0,))  # the space's ladder is a database row
    reminder = NS(subject="8", due_at="another day", offset_seconds=0)
    assert reminders._current_payment(SPACE, reminder, None) is None and asked == []
    registration.status = "registered"
    reminders._current_payment(SPACE, reminder, None)
    assert asked == [1]


@pytest.mark.parametrize("status", ["rejected", "waitlisted", "registered"])
def test_the_members_list_says_why_and_asks_for_no_money(registration, monkeypatch, status):
    registration.status = status
    closed = status != "registered"
    said = {"rejected": "rejected", "waitlisted": "waiting list"}.get(status, "nothing")
    charge = _charge(online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT)
    monkeypatch.setattr(payment_rows_l5, "upi_details", lambda *_: {"vpa": "lab@upi"})
    offline = {"policies": {1: NS(payment_instructions="Pay at the desk")}, "claims": {}, "enabled": {1},
               "unit_instructions": {}, "unplaced": checkout_subject.unplaced_reasons([charge])}
    serializer = MemberPaymentSerializer(context={
        "payment_offline": offline, "payment_rails": {(1, charge.subject_type): True}, "native_session": True,
        "cancelled_pending_payment_ids": checkout_subject.cancelled_pending_payment_ids([charge])})
    assert (said in serializer.get_not_payable_reason(charge)) is closed
    assert serializer.get_continue_in_app(charge) is not closed
    assert serializer.get_online_payment_available(charge) is not closed
    shown = payment_rows_l5.offline_collection(charge, offline)
    assert shown["claimable"] is not closed
    assert (shown["upi"], shown["instructions"]) == ((None, "") if closed else ({"vpa": "lab@upi"}, "Pay at the desk"))


def test_paid_and_other_charges_are_never_looked_up(registration):
    others = [_charge(status=Payment.Status.PAID_OFFLINE), _charge(subject_type=Payment.SubjectType.LOAN_DEPOSIT)]
    assert checkout_subject.unplaced_reasons(others) == {}


def test_owed_totals_leave_out_what_must_not_be_paid():
    rows = Payment.objects.filter(member_id=4, status=Payment.Status.PENDING)
    sql = str(rows.exclude(outstanding._closed()).query)
    assert "NOT (" in sql and "EXISTS" in sql and "rejected" in sql and "waitlisted" in sql and "pending" in sql
