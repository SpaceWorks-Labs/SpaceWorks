"""While staff decide a recorded payment, the application is not ended and nothing asks for money
(backend-B05-r10). Without a database: the real functions, stubbed reads."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.makerspaces import membership_admission, membership_admission_payments as admission
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.payments import checkout_coordination, checkout_subject, reconciliation, reminders
from apps.payments.models import Payment


def _row(status=Payment.Status.PENDING):
    return SimpleNamespace(state="awaiting_payment", user_id=9, admission_payment_id=3, pk=5, makerspace=None,
                           admission_payment=SimpleNamespace(pk=3, status=status))


@pytest.fixture
def writes(monkeypatch):
    move, cancel = Mock(), Mock(return_value=None)
    monkeypatch.setattr(membership_admission, "transition", move)
    monkeypatch.setattr(reconciliation, "cancel_pending", cancel)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: True)
    return move, cancel


@pytest.mark.parametrize(("actor", "words"), [(2, "Confirm or reject the recorded payment first"),
                                              (9, "checking your payment")])
def test_an_application_is_not_ended_while_its_payment_is_checked(writes, actor, words):
    with pytest.raises(AdmissionError) as refusal:
        admission.close_admission(SimpleNamespace(pk=actor), _row(), "revoked")
    assert words in str(refusal.value.detail)
    assert not writes[0].called and not writes[1].called


def test_removing_a_member_does_not_cancel_a_charge_being_checked(monkeypatch, writes):
    rows = MagicMock()
    rows.objects.filter.return_value.order_by.return_value = [_row()]
    monkeypatch.setattr(admission, "MembershipRequest", rows)
    membership = SimpleNamespace(makerspace=None, user=None)
    with pytest.raises(AdmissionError):
        admission.cancel_for_admitted_member(SimpleNamespace(pk=2), membership)
    assert not writes[1].called


def test_a_settled_charge_never_blocks_the_close(writes):
    admission.close_admission(SimpleNamespace(pk=2), _row(Payment.Status.PAID_OFFLINE), "revoked")
    assert writes[0].called


@pytest.mark.parametrize("checking", [True, False])
def test_no_ledger_reminder_while_the_payment_is_checked(monkeypatch, checking):
    from django.utils import timezone

    now = timezone.now()
    payment = SimpleNamespace(pk=3)
    found = MagicMock()
    found.filter.return_value.first.return_value = payment
    monkeypatch.setattr(reminders, "_eligible", lambda _space: True)
    monkeypatch.setattr(reminders, "_payments", lambda _space: found)
    monkeypatch.setattr(reminders, "_steps", lambda _space, _payment: (now, (0,)))
    monkeypatch.setattr(reminders, "to_local", lambda _space, at: at)
    monkeypatch.setattr(checkout_subject, "subject_is_cancelled", lambda _payment: False)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: checking)
    reminder = SimpleNamespace(subject="3", due_at=now, offset_seconds=0, remind_at=now, kind="day:0")
    assert reminders._current_payment(None, reminder, now) is (None if checking else payment)


def test_no_membership_payment_notice_while_the_payment_is_checked(monkeypatch):
    from apps.makerspaces import notifications_p2_members as notices

    row = SimpleNamespace(state="awaiting_payment", expires_at=None, makerspace_id=1, admission_payment_id=3, user_id=9, pk=5)
    monkeypatch.setattr(notices, "_request", lambda _envelope: row)
    monkeypatch.setattr(notices, "REQUEST_EVENTS", {"payment_due": {"awaiting_payment"}})
    monkeypatch.setattr(notices, "request_revision", lambda _row, _event: "r")
    monkeypatch.setattr(checkout_coordination, "settlement_pending_ids", lambda _space: [3])
    envelope = SimpleNamespace(event="payment_due", stream="x", revision="r", audience="requester", recipient_id=9)
    assert notices.request_eligible(envelope) is False
