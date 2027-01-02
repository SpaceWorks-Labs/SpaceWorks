"""Money on its way is never cancelled under; a member can always leave; an application waits for the
decision (backend-B05-r11 and r12). Without a database: the real functions, stubbed reads."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from django.utils import timezone

from apps.makerspaces import membership_admission_bulk as bulk
from apps.makerspaces import membership_admission_payments as admission
from apps.makerspaces import membership_charge_holds as holds
from apps.makerspaces import membership_claim_reminders as reminders
from apps.makerspaces import membership_payments, membership_plan_promise, scheduled_scope
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.payments import checkout_coordination, checkout_subject, debits, notifications_l5, reconciliation
from apps.payments import settlement_supersede
from apps.payments.models import Payment
from apps.tenant_migration import gate_runtime

CHECKED, BANK = "membership_payment_being_checked", "membership_bank_payment_pending"


def _charge(subject=Payment.SubjectType.MEMBERSHIP_TERM, **values):
    return SimpleNamespace(**{"pk": 3, "status": Payment.Status.PENDING, "member_id": 9, "subject_type": subject,
                              **values})


def _under_way(monkeypatch, state):
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: state == "checked")
    monkeypatch.setattr(debits, "pending", lambda _payment: state == "bank")


@pytest.mark.parametrize(("state", "actor", "code", "words"), [
    ("checked", 2, CHECKED, "Confirm or reject the recorded payment first."),
    ("checked", 9, CHECKED, "The space is checking your payment. Do not pay again."),
    ("bank", 2, BANK, "A bank payment is on its way. Wait until it arrives or fails."),
    ("bank", 9, BANK, "Your bank payment is on its way. Do not pay again."),
])
def test_ending_an_application_is_refused_in_plain_words(monkeypatch, state, actor, code, words):
    _under_way(monkeypatch, state)
    with pytest.raises(AdmissionError) as refusal:
        holds.refuse_while_money_under_way(SimpleNamespace(pk=actor), _charge())
    assert (str(refusal.value.detail["code"]), str(refusal.value.detail["detail"])) == (code, words)
    assert bulk._detail(refusal.value) == words


@pytest.mark.parametrize("subject", holds.MEMBERSHIP_SUBJECTS)
@pytest.mark.parametrize("state", ["checked", "bank"])
def test_every_membership_charge_is_kept_not_refused(monkeypatch, subject, state):
    """The one function every cancel goes through, so removing and leaving always succeed."""
    _under_way(monkeypatch, state)
    payment = _charge(subject, save=Mock())
    model = MagicMock()
    model.Status, model.SubjectType = Payment.Status, Payment.SubjectType
    charges = model.objects.select_for_update.return_value.filter.return_value
    charges.filter.return_value = charges.order_by.return_value = charges
    charges.first.return_value = payment
    monkeypatch.setattr(reconciliation, "Payment", model)
    monkeypatch.setattr(reconciliation, "lock_makerspaces", create_autospec(reconciliation.lock_makerspaces))
    monkeypatch.setattr(reconciliation.transaction, "atomic", nullcontext)
    result = reconciliation.cancel_pending.__wrapped__(makerspace=SimpleNamespace(pk=1), subject_type=subject,
                                                       subject_id=4, actor=None)
    assert result is payment and payment.status == Payment.Status.PENDING and not payment.save.called


@pytest.mark.parametrize("state", ["checked", "bank"])
def test_removing_an_admitted_member_does_not_wait_for_the_payment(monkeypatch, state):
    _under_way(monkeypatch, state)
    rows = MagicMock()
    rows.objects.filter.return_value.order_by.return_value = [SimpleNamespace(pk=5)]
    cancel = Mock()
    monkeypatch.setattr(admission, "MembershipRequest", rows)
    monkeypatch.setattr(reconciliation, "cancel_pending", cancel)
    admission.cancel_for_admitted_member(SimpleNamespace(pk=2), SimpleNamespace(makerspace=None, user=None))
    cancel.assert_called_once()  # which keeps it, per the test above


def test_leaving_closes_an_open_application_without_waiting(monkeypatch):
    from apps.makerspaces import membership_admission as joining

    _under_way(monkeypatch, "checked")
    moved, cancel = Mock(), Mock(return_value=None)
    monkeypatch.setattr(joining, "transition", moved)
    monkeypatch.setattr(reconciliation, "cancel_pending", cancel)
    row = SimpleNamespace(pk=5, state="awaiting_payment", makerspace=None, admission_payment_id=3,
                          admission_payment=_charge(Payment.SubjectType.MEMBERSHIP_REQUEST))
    with pytest.raises(AdmissionError):
        admission.close_admission(None, row)
    assert not moved.called
    admission.close_admission(None, row, "revoked", leaving=True)
    moved.assert_called_once_with(None, row, "revoked")
    cancel.assert_called_once()  # which keeps the charge


def test_a_closed_application_charge_is_cancelled_once_nothing_is_coming(monkeypatch):
    subject, cancel = Payment.SubjectType.MEMBERSHIP_REQUEST, Mock()
    row = SimpleNamespace(pk=3, makerspace="space", makerspace_id=1, subject_type=subject, subject_id=5)
    monkeypatch.setattr(reminders, "rbac", MagicMock())
    monkeypatch.setattr(reminders.rotation, "turn", lambda *_args: [row])
    monkeypatch.setattr(scheduled_scope, "live_space_ids", lambda _module, *_rest: [1])
    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", lambda *_args, **_kwargs: nullcontext(True))
    monkeypatch.setattr(reconciliation, "cancel_pending", cancel)
    reminders.cancel_left_behind(limit=10, counts={})
    called = dict(cancel.call_args.kwargs)
    assert called.pop("may_cancel") and called == {
        "makerspace": "space", "subject_type": subject, "subject_id": 5, "actor": None, "payment_id": 3}


@pytest.mark.parametrize("state", ["checked", "bank"])
def test_joining_again_keeps_the_older_charge_money_is_coming_for(monkeypatch, state):
    _under_way(monkeypatch, state)
    older, cancel = _charge(Payment.SubjectType.MAKERSPACE_MEMBERSHIP), Mock()
    model = MagicMock()
    model.Status, model.SubjectType = Payment.Status, Payment.SubjectType
    charges = model.objects.filter.return_value
    charges.filter.return_value.first.side_effect = [None, older]
    monkeypatch.setattr(membership_payments, "Payment", model)
    monkeypatch.setattr(membership_payments, "cancel_pending", cancel)
    membership = SimpleNamespace(pk=4, makerspace=SimpleNamespace(pk=1), activated_at=1)
    assert membership_payments._get_or_create(membership, None) is older
    cancel.assert_not_called()


def test_confirming_a_claim_is_never_refused_as_lapsed_a_new_desk_entry_is(monkeypatch):
    _under_way(monkeypatch, "")
    monkeypatch.setattr(membership_plan_promise, "lapsed_for", lambda _payment, _at: True)
    payment = _charge(Payment.SubjectType.MEMBERSHIP_REQUEST)
    with pytest.raises(checkout_subject.PaymentPlanClosed):
        checkout_subject.require_recordable_subject(payment)
    for named in ({"claim_id": 1}, {"confirmation_id": 2}):
        with settlement_supersede.keeping(**named):
            checkout_subject.require_recordable_subject(payment)


@pytest.mark.parametrize(("age", "week"), [(timedelta(days=8), 1), (timedelta(days=13), 1),
                                           (timedelta(days=15), 2)])
def test_an_undecided_claim_is_repeated_once_per_week(monkeypatch, age, week):
    now = timezone.now()
    claim = SimpleNamespace(created_at=now - age, payment=SimpleNamespace(makerspace_id=1))
    scope, remind = MagicMock(), Mock()
    turns = iter([[claim], []])  # claims, then proposals
    monkeypatch.setattr(reminders.rotation, "turn", lambda *_args: next(turns))
    monkeypatch.setattr(reminders, "rbac", scope)
    monkeypatch.setattr(scheduled_scope, "live_space_ids", lambda _module, *_rest: [1])
    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", lambda *_args, **_kwargs: nullcontext(True))
    monkeypatch.setattr(notifications_l5, "remind_claim", remind)
    reminders.remind_undecided(now=now, limit=10, counts={})
    remind.assert_called_once_with(claim, week)
    assert scope.scope_for_scheduled_work.return_value.filter.call_args.kwargs["created_at__lte"] == now - reminders.WEEK


def test_the_weekly_notice_has_its_own_identity_per_week(monkeypatch):
    sent = Mock()
    monkeypatch.setattr(notifications_l5, "_notify", sent)
    claim = SimpleNamespace(payment=object())
    notifications_l5.remind_claim.__wrapped__(claim, 2)  # the wrapper opens a savepoint
    assert sent.call_args.args[2:] == ("paid_claim_received", "week:2")
