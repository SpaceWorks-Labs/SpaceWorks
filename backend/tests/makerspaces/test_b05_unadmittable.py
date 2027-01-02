"""Nobody is charged, or approved, for an application that can never admit them; reminders stay quiet
where paying is refused (backend-B05 r9). Without a database: the real functions, stubbed reads."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.core import lock_order
from apps.makerspaces import membership_admission, membership_join_order, membership_legacy
from apps.makerspaces import membership_admission_payments as admission
from apps.makerspaces import membership_plan_policy, membership_vouching as vouching, notifications_p2_vouches
from apps.payments import checkout_coordination, checkout_subject, debits, reconciliation, reminders
from apps.payments.models import Payment


def _vouch(monkeypatch, *, managed, access="active", state="requested"):
    makerspace = SimpleNamespace(pk=1)
    row = SimpleNamespace(pk=5, state=state, user_id=9, user=SimpleNamespace(access_status=access),
                          selected_plan=None, expires_at=None, approved_at=None, admission_managed=managed,
                          vouches=MagicMock(), save=Mock())
    row.vouches.filter.return_value.exists.return_value = False
    policy = SimpleNamespace(voucher_min_tenure_days=0, voucher_pending_limit=9, vouches_required=1,
                             vouch_expiry_days=5, vouch_replaces_approval=True)
    member = SimpleNamespace(activated_at=None, created_at=vouching.timezone.now() - timedelta(days=9))
    requests, members, vouches, scope, advance, move = (MagicMock() for _ in range(6))
    requests.objects.select_for_update.return_value.get.return_value = row
    vouches.objects.filter.return_value.count.return_value = 0
    scope.scope_by_makerspace.return_value.filter.return_value.first.return_value = member
    for name, value in {"MembershipRequest": requests, "MakerspaceMembership": members, "MembershipVouch": vouches,
                        "rbac": scope, "advance": advance, "transition": move, "audit": MagicMock(),
                        "require_module_locked": Mock(return_value=makerspace),
                        "ensure_join_allowed": Mock(return_value=policy), "feature_enabled": Mock(return_value=True),
                        "vouching_on": Mock(return_value=True), "staff_revoked": Mock(return_value=False)}.items():
        monkeypatch.setattr(vouching, name, value)
    valid = Mock()
    valid.return_value.count.return_value = 1
    monkeypatch.setattr(vouching, "valid_vouches", valid)
    monkeypatch.setattr(vouching.transaction, "atomic", nullcontext)
    monkeypatch.setattr(lock_order, "lock_makerspace", create_autospec(lock_order.lock_makerspace))
    monkeypatch.setattr(membership_plan_policy, "plan_policy", lambda _space, _plan, value: value)
    monkeypatch.setattr(notifications_p2_vouches, "notify_vouch", Mock())
    monkeypatch.setattr(membership_join_order, "effective_order", Mock(return_value="direct"))
    vouching.vouch_for_request(SimpleNamespace(pk=2), SimpleNamespace(pk=5, makerspace_id=1))
    return advance, move


@pytest.mark.parametrize(("managed", "access"), [(False, "active"), (True, "restricted")])
def test_the_last_vouch_leaves_an_application_it_cannot_admit_to_staff(monkeypatch, managed, access):
    advance, move = _vouch(monkeypatch, managed=managed, access=access)
    advance.assert_not_called()
    assert move.call_args.args[2] == "requested"


def test_the_last_vouch_still_admits_an_application_made_under_the_rules(monkeypatch):
    advance, _ = _vouch(monkeypatch, managed=True)
    advance.assert_called_once()


@pytest.mark.parametrize(("status", "cancelled"), [(Payment.Status.PENDING, True), (Payment.Status.PAID_OFFLINE, False)])
def test_a_charge_that_can_never_admit_is_released(monkeypatch, status, cancelled):
    payment = SimpleNamespace(status=status)
    cancel, refund, move = Mock(return_value=payment), Mock(), Mock()
    monkeypatch.setattr(debits, "pending", lambda _payment: False)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: False)
    monkeypatch.setattr(reconciliation, "cancel_pending", cancel)
    monkeypatch.setattr(admission, "open_admission_refund", refund)
    monkeypatch.setattr(membership_admission, "transition", move)
    row = SimpleNamespace(pk=5, makerspace=None, approved_at=1, approved_by=1, save=Mock())
    assert admission.release_unadmittable(row, payment)
    assert cancel.called is cancelled and row.approved_at is None and move.call_args.args[2] == "requested"
    refund.assert_called_once_with(payment)  # opens a case only when money came in


def test_approval_the_older_way_refuses_a_restricted_account(monkeypatch):
    row = SimpleNamespace(pk=5, makerspace_id=1, assigned_role_id=None, state="requested",
                          user=SimpleNamespace(is_active=True, email="a@b.test", access_status="restricted"))
    requests, activate = MagicMock(), Mock()
    requests.State = membership_legacy.MembershipRequest.State
    requests.objects.select_related.return_value.get.return_value = row
    requests.objects.select_for_update.return_value.get.return_value = row
    monkeypatch.setattr(membership_legacy, "MembershipRequest", requests)
    monkeypatch.setattr(membership_legacy, "lock_makerspace", create_autospec(membership_legacy.lock_makerspace))
    monkeypatch.setattr(membership_legacy, "_activate_membership", activate)
    monkeypatch.setattr(membership_legacy.transaction, "atomic", nullcontext)
    with pytest.raises(ValidationError, match="unrestricted"):
        membership_legacy._approve_request(None, row, SimpleNamespace(slug="member"))
    activate.assert_not_called()


@pytest.mark.parametrize("refused", [True, False])
def test_a_reminder_is_not_sent_for_a_charge_nobody_may_pay(monkeypatch, refused):
    now = vouching.timezone.now()
    payment = SimpleNamespace(pk=3)
    found = MagicMock()
    found.filter.return_value.first.return_value = payment
    monkeypatch.setattr(reminders, "_eligible", lambda _space: True)
    monkeypatch.setattr(reminders, "_payments", lambda _space: found)
    monkeypatch.setattr(reminders, "_steps", lambda _space, _payment: (now, (0,)))
    monkeypatch.setattr(reminders, "_days", lambda _space: [0])  # one reminder, on the due day
    monkeypatch.setattr(reminders, "to_local", lambda _space, at: at)
    monkeypatch.setattr(checkout_subject, "subject_is_cancelled", lambda _payment: refused)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: False)
    reminder = SimpleNamespace(subject="3", due_at=now, offset_seconds=0, remind_at=now, kind="day:0")
    assert reminders._current_payment(None, reminder, now) is (None if refused else payment)


def test_an_applicant_cannot_cancel_while_staff_check_their_payment(monkeypatch):
    from apps.makerspaces import views_admission

    space = SimpleNamespace(pk=1)
    row = SimpleNamespace(state="awaiting_payment", admission_payment_id=3, admission_payment=SimpleNamespace(pk=3))
    close = Mock()
    monkeypatch.setattr(views_admission, "own_admission_space", lambda _user, _pk: space)
    monkeypatch.setattr(views_admission, "lock_makerspace", create_autospec(views_admission.lock_makerspace, return_value=space))
    monkeypatch.setattr(views_admission, "require_module", Mock())
    monkeypatch.setattr(views_admission, "get_object_or_404", Mock(return_value=row))
    monkeypatch.setattr(views_admission, "MembershipRequest", MagicMock())
    monkeypatch.setattr(views_admission.transaction, "atomic", nullcontext)
    monkeypatch.setattr(debits, "pending", lambda _payment: False)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: True)
    monkeypatch.setattr(admission, "close_admission", close)
    with pytest.raises(Exception, match="checking your payment"):
        views_admission.MemberAdmissionCancelView().post(SimpleNamespace(user=None), 1, 5)
    close.assert_not_called()


def test_the_release_sweep_runs_wherever_admissions_expire():
    from apps.space_controls.write_policy import READ_ONLY_OPERATIONS

    assert {"membership_admission_expiry", "membership_admission_release"} <= READ_ONLY_OPERATIONS


def test_an_applicant_cannot_cancel_while_their_bank_payment_runs(monkeypatch):
    from apps.makerspaces import views_admission

    space = SimpleNamespace(pk=1)
    row = SimpleNamespace(state="awaiting_payment", admission_payment_id=3, admission_payment=SimpleNamespace(pk=3))
    close = Mock()
    monkeypatch.setattr(views_admission, "own_admission_space", lambda _user, _pk: space)
    monkeypatch.setattr(views_admission, "lock_makerspace", create_autospec(views_admission.lock_makerspace, return_value=space))
    monkeypatch.setattr(views_admission, "require_module", Mock())
    monkeypatch.setattr(views_admission, "get_object_or_404", Mock(return_value=row))
    monkeypatch.setattr(views_admission, "MembershipRequest", MagicMock())
    monkeypatch.setattr(views_admission.transaction, "atomic", nullcontext)
    monkeypatch.setattr(debits, "pending", lambda _payment: True)
    monkeypatch.setattr(admission, "close_admission", close)
    with pytest.raises(Exception, match="bank payment is on its way"):
        views_admission.MemberAdmissionCancelView().post(SimpleNamespace(user=None), 1, 5)
    close.assert_not_called()
