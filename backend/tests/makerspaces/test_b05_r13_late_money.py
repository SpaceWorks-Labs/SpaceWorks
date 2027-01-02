"""Money recorded after somebody left is owed back once; a charge nobody pays ends (backend-B05-r13).
Without a database: the real functions, stubbed reads. The whole way is `test_b05_r13_leave_then_decide`."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from django.utils import timezone

from apps.core import lock_order
from apps.makerspaces import membership_claim_reminders as clean_up
from apps.makerspaces import membership_left_charges as left
from apps.makerspaces import scheduled_scope
from apps.makerspaces.membership_charge_holds import MEMBERSHIP_SUBJECTS
from apps.operations.cloud_jobs import rotation
from apps.payments import (
    admission_settlement, notifications_l5, reconciliation, refund_policy_membership, services_refund_cases,
    services_refund_partial,
)
from apps.payments.models import Payment
from apps.tenant_migration import gate_runtime

NOW = timezone.now()
TERM_KINDS = (Payment.SubjectType.MEMBERSHIP_TERM, Payment.SubjectType.MEMBERSHIP_TERM_START)


def test_every_kind_is_asked_about_and_dues_only_while_the_person_is_gone():
    where = str(Payment.objects.filter(left.over()).query).split(" WHERE ", 1)[1]
    for kind in MEMBERSHIP_SUBJECTS:
        assert f'"subject_type" = {kind.value})' in where
    dues = where.split(f'"subject_type" = {Payment.SubjectType.MAKERSPACE_MEMBERSHIP.value})', 1)[0]
    assert '"status" = revoked' in dues


@pytest.fixture
def owed(monkeypatch):
    """One paid charge that is over; tests change what they are about."""
    state = SimpleNamespace(over=True, case=False, policy=object(), ended=NOW - timedelta(days=8), settled=NOW)
    payment = SimpleNamespace(pk=3, makerspace_id=1, member_id=9, amount=20, status=Payment.Status.PAID_OFFLINE,
                              subject_type=TERM_KINDS[0], refund_cases=MagicMock())
    payment.refund_cases.filter.return_value.exists.side_effect = lambda: state.case
    payments = MagicMock()
    payments.filter.return_value.first.return_value = payment
    payments.filter.return_value.exists.side_effect = lambda: state.over
    payments.select_for_update.return_value.get.return_value = payment
    monkeypatch.setattr(left, "Payment", SimpleNamespace(objects=payments))
    monkeypatch.setattr(left, "MakerspaceMembership", MagicMock())
    monkeypatch.setattr(left, "over", Mock())
    monkeypatch.setattr(left, "ended_at", lambda _payment: state.ended)
    monkeypatch.setattr(left, "settled_at", lambda _payment: state.settled)
    monkeypatch.setattr(lock_order, "lock_makerspaces", create_autospec(lock_order.lock_makerspaces))
    monkeypatch.setattr(gate_runtime, "tenant_write", lambda _space: nullcontext())
    monkeypatch.setattr(refund_policy_membership, "term_for_payment", lambda _payment: None)
    monkeypatch.setattr(refund_policy_membership, "membership_policy", lambda *_args: state.policy)

    def opened(*_args, **_kwargs):
        state.case = True
        return "case"

    state.payment, state.by_policy, state.in_full = payment, Mock(side_effect=opened), Mock(side_effect=opened)
    monkeypatch.setattr(services_refund_cases, "open_due_case", state.by_policy)
    monkeypatch.setattr(services_refund_partial, "add_due_share", state.in_full)
    return state


@pytest.mark.parametrize("policy", [True, False])
@pytest.mark.parametrize("kind", MEMBERSHIP_SUBJECTS)
def test_late_money_opens_one_case_however_often_it_is_asked(owed, kind, policy):
    owed.payment.subject_type, owed.policy = kind, object() if policy else None
    results = [left.open_case_for_late_money(3), left.open_case_for_late_money(3)]  # settlement, then sweeper
    assert results == ["case", None]
    by_policy = policy and kind in TERM_KINDS
    assert (owed.by_policy.call_count, owed.in_full.call_count) == ((1, 0) if by_policy else (0, 1))
    if by_policy:
        assert owed.by_policy.call_args.kwargs["cancelled_at"] == owed.ended
    else:
        assert owed.in_full.call_args.kwargs["amount"] == 20
        assert owed.in_full.call_args.kwargs["take_over"], "withdrawing their own request must not drop it"


@pytest.mark.parametrize("change", [
    {"over": False}, {"case": True}, {"ended": None}, {"settled": None}, {"settled": NOW - timedelta(days=9)},
], ids=["stayed", "has-a-case", "no-end", "never-recorded", "paid-before-leaving"])
def test_no_case_otherwise(owed, change):
    vars(owed).update(change)
    assert left.open_case_for_late_money(3) is None
    assert not owed.by_policy.called and not owed.in_full.called


class _Entries(list):
    """Audit rows as (action, meta, created_at), read the way `scoped(AuditLog, ...)` is."""

    def filter(self, *, action__in, **_target):
        return _Entries(row for row in self if row[0] in action__in)

    def order_by(self, _field):
        return self

    def values_list(self, *fields, flat=False):
        places = [("action", "meta", "created_at").index(field) for field in fields]
        return _Entries(row[places[0]] if flat else tuple(row[place] for place in places) for row in self)

    def first(self):
        return self[0] if self else None


AFTER = "payment.paid_after_terminal"


@pytest.mark.parametrize("rows, late", [
    ([("payment.paid_online", {}, 1)], True),
    ([("payment.paid_offline", {}, -1)], False),
    ([(AFTER, {"prior_status": "waived"}, 1)], True),
    ([(AFTER, {"prior_status": "waived"}, -1)], False),
    ([("payment.paid_offline", {}, -1), (AFTER, {"prior_status": "paid_offline"}, 1)], False),
    ([(AFTER, {"prior_status": "paid_offline"}, 1)], False),
], ids=["late", "before", "waived-then-paid-late", "waived-then-paid-before", "second-capture",
        "second-capture-of-an-imported-charge"])
def test_when_the_money_was_recorded(monkeypatch, rows, late):
    """A waived charge can still be paid on an open checkout page; that writes its own audit action (P2)."""
    entries = _Entries((action, meta, NOW + timedelta(days=days)) for action, meta, days in rows)
    monkeypatch.setattr("apps.operations.notifications_p2.scoped", lambda *_args: entries)
    monkeypatch.setattr(left, "ended_at", lambda _payment: NOW)
    assert left.late_end(SimpleNamespace(pk=3, makerspace_id=1)) == (NOW if late else None)


@pytest.mark.parametrize("status, asked", [("paid_online", True), ("paid_offline", True), ("waived", False),
                                           ("canceled", False)])
@pytest.mark.parametrize("kind", MEMBERSHIP_SUBJECTS)
def test_settling_any_membership_charge_asks_at_once(monkeypatch, kind, status, asked):
    late, resumed = Mock(), Mock()
    monkeypatch.setattr(admission_settlement.transaction, "on_commit", lambda run: run())
    monkeypatch.setattr(left, "open_case_for_late_money", late)
    monkeypatch.setattr("apps.makerspaces.membership_admission_payments.resume_after_payment", resumed)
    admission_settlement.resume_admission_after_settlement(SimpleNamespace(pk=3, subject_type=kind, status=status))
    assert late.called is asked
    assert resumed.called is (kind == Payment.SubjectType.MEMBERSHIP_REQUEST and status != "canceled")


def test_a_failing_charge_stops_neither_the_next_one_nor_the_reminders(monkeypatch):
    charges = [SimpleNamespace(pk=pk, makerspace="space", makerspace_id=1, subject_type=kind, subject_id=pk + 10)
               for pk, kind in ((1, TERM_KINDS[0]), (2, TERM_KINDS[1]))]
    claims = [SimpleNamespace(pk=pk, created_at=NOW - timedelta(days=8), payment=SimpleNamespace(makerspace_id=1))
              for pk in (5, 6)]
    cancel, remind = Mock(side_effect=[RuntimeError, None]), Mock(side_effect=[RuntimeError, None])
    batches = {"membership-charges:left": charges, "membership-payments:claim": claims}
    monkeypatch.setattr(rotation, "turn", lambda _rows, label, _limit: batches.get(label, []))
    monkeypatch.setattr(clean_up, "rbac", MagicMock())
    monkeypatch.setattr(scheduled_scope, "live_space_ids", lambda _module, *_rest: [1])
    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", lambda *_args, **_kwargs: nullcontext(True))
    monkeypatch.setattr(reconciliation, "cancel_pending", cancel)
    monkeypatch.setattr(notifications_l5, "remind_claim", remind)
    clean_up.after_the_sweep(now=NOW, limit=2, counts={})
    assert [call.kwargs["payment_id"] for call in cancel.call_args_list] == [1, 2]
    assert [call.args[0].pk for call in remind.call_args_list] == [5, 6]


def test_a_broken_clean_up_does_not_silence_the_reminders(monkeypatch):
    remind = Mock()
    monkeypatch.setattr(clean_up, "cancel_left_behind", Mock(side_effect=RuntimeError))
    monkeypatch.setattr(clean_up, "remind_undecided", remind)
    clean_up.after_the_sweep(now=NOW, limit=2, counts={})
    remind.assert_called_once()
