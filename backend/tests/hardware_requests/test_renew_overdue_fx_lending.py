"""persona-fx-lending F14: renewing an overdue loan lands in the future and keeps the overdue days for the fee."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.hardware_requests import workflow
from apps.hardware_requests.renewal_late_days import overdue_renewal_periods
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db


def test_a_loan_ten_days_overdue_renewed_for_seven_is_due_in_seven_days():
    old_due = timezone.now() - timedelta(days=10)
    space, _, _, _, loan, policy, _ = setup_loan("renew-overdue", due_at=old_due)
    policy.loan_renewal_days = 7
    policy.save(update_fields=["loan_renewal_days"])
    before = timezone.now()
    workflow.renew_loan(make_member("renew-overdue-manager", space), loan, staff=True)
    loan.refresh_from_db()
    assert loan.return_due_at >= before + timedelta(days=7) - timedelta(minutes=1)
    periods = overdue_renewal_periods(loan)
    assert len(periods) == 1
    assert periods[0][0] == old_due
    assert (periods[0][1] - periods[0][0]) >= timedelta(days=10)


def test_a_renewal_before_the_due_date_extends_from_the_due_date_and_records_no_overdue():
    due = timezone.now() + timedelta(days=2)
    space, _, _, _, loan, policy, _ = setup_loan("renew-early", due_at=due)
    policy.loan_renewal_days = 7
    policy.save(update_fields=["loan_renewal_days"])
    workflow.renew_loan(make_member("renew-early-manager", space), loan, staff=True)
    loan.refresh_from_db()
    assert loan.return_due_at >= due + timedelta(days=7) - timedelta(hours=2)
    assert overdue_renewal_periods(loan) == []
