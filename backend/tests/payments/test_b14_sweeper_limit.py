"""backend-B14 F6: charges the policy owes nothing on do not use up the sweep's limit. No database."""

from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.payments import refund_case_sweeper as sweeper


@pytest.fixture
def one_space(monkeypatch):
    """The sweep over one space with nothing to do in any part."""
    from apps.hardware_requests import tasks_loans
    from apps.makerspaces import membership_admission_payments
    from apps.payments import refund_membership_term
    from apps.payments.donations import tasks as donation_tasks
    from apps.separability import tombstones

    space = SimpleNamespace(pk=1)
    spaces = MagicMock()
    spaces.order_by.return_value.iterator.return_value = [space]
    at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(sweeper.rbac, "scope_for_scheduled_work", lambda *a, **k: spaces)
    monkeypatch.setattr(sweeper, "sweep_since", lambda _now: at)
    monkeypatch.setattr(sweeper, "here_since", lambda _space: None)  # never moved, never restored
    monkeypatch.setattr(sweeper, "fanout_tenant_write", lambda *a, **k: nullcontext(True))
    monkeypatch.setattr(sweeper, "_release_cancelled_charges", lambda *a, **k: None)
    monkeypatch.setattr(sweeper, "missed_admission_cases", create_autospec(sweeper.missed_admission_cases, side_effect=lambda *a, **k: []))
    monkeypatch.setattr(sweeper, "_open_late_membership_cases", lambda *a, **k: None)
    monkeypatch.setattr(sweeper, "missed_registration_cases", lambda *a, **k: [])  # its own limit: test_b14_r7_*
    monkeypatch.setattr(sweeper, "_repeat_steps", lambda *a, **k: None)  # test_refund_sweep_units.py
    monkeypatch.setattr(sweeper, "missed_membership_cases", lambda *a, **k: [])
    monkeypatch.setattr(tasks_loans, "sweep_missing_loan_charges", lambda **k: None)
    monkeypatch.setattr(refund_membership_term, "retry_term_ends", lambda *a, **k: None)
    monkeypatch.setattr(donation_tasks, "sweep_paid_donations", lambda *a, **k: None)
    monkeypatch.setattr(tombstones, "app_is_tombstoned", lambda label: label in ("procurement", "machines"))
    monkeypatch.setattr(membership_admission_payments, "open_admission_refund", lambda payment, **_more: None)
    return at


def test_admissions_that_keep_failing_do_not_hold_back_the_later_ones(monkeypatch, one_space):
    """R31 L8: the limit used to cut the list to the same oldest charges on every run."""
    from apps.makerspaces import membership_admission_payments

    waiting, tried = [SimpleNamespace(pk=pk) for pk in (1, 2, 3)], []

    def refuse(payment, **_more):
        tried.append(payment.pk)
        raise RuntimeError("fixture failure")

    monkeypatch.setattr(sweeper, "missed_admission_cases", lambda space, *, since, limit=None: waiting[:limit])
    monkeypatch.setattr(membership_admission_payments, "open_admission_refund", refuse)
    monkeypatch.setattr(sweeper, "step_failed", lambda *a, **k: None)
    assert [sweeper.rebuild_missed_refund_cases(limit=1)["failed"] for _run in range(4)] == [1] * 4
    assert tried == [1, 2, 3, 1]


def test_zero_owed_charges_do_not_starve_an_owed_one(monkeypatch, one_space):
    from apps.payments import services_refund_cases

    zero_one, zero_two, owed = (SimpleNamespace(pk=pk) for pk in (1, 2, 3))
    opened = []
    monkeypatch.setattr(sweeper, "missed_membership_cases", lambda *a, **k: [
        (row, "membership_cancelled", one_space) for row in (zero_one, zero_two, owed)])
    monkeypatch.setattr(sweeper, "assess", lambda payment, **k: (500 if payment is owed else 0, {}))
    monkeypatch.setattr(services_refund_cases, "open_due_case",
                        lambda payment, **k: opened.append(payment.pk) or payment)

    counts = sweeper.rebuild_missed_refund_cases(limit=1)

    assert opened == [3]
    assert (counts["opened"], counts["skipped"], counts["failed"]) == (1, 2, 0)


def test_a_refunded_admission_does_not_use_up_the_limit(monkeypatch):
    """B14 r2 F8: the admissions query is cut to the limit only after dropping what owes nothing."""
    from apps.makerspaces.models import MembershipRequest

    refunded, owed = (SimpleNamespace(pk=pk, currency="inr") for pk in (1, 2))
    payments = MagicMock()
    payments.objects.filter.return_value.exclude.return_value.order_by.return_value.iterator.return_value = iter(
        [refunded, owed])
    monkeypatch.setattr(sweeper, "Payment", payments)
    monkeypatch.setattr(MembershipRequest, "objects", MagicMock())
    monkeypatch.setattr(sweeper, "refundable_balance", lambda row: 500 if row is owed else 0)

    assert sweeper.missed_admission_cases(SimpleNamespace(pk=1), since=None, limit=1) == [owed]
