"""Round 32 lane D shard 11 (decisions 627, 760, 1016): loan renewal and the pickup sweep task (persisted ``tests/hardware_requests/loan_policy_helpers.setup_loan`` world), real function bodies.

* ``renewal_workflow.renew_loan``  the new due date is the old one plus ONE CALENDAR DAY in the space zone (New York), keeping the local wall time: across the spring change the step is 23 elapsed hours, across the
  fall change 25, never a fixed 24 h; the linked public loan follows in step and the renewal is counted
* ``tasks_loans.sweep_loan_pickups_task``  clock-free: expires due requests, then reminds expiring pickups (each already a registered proof), returns the expiry result
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.census.ad_common_census_D04 import freeze
from tests.census.round11_r15b_world_census_D04 import composite
from tests.census.scenarios_census_D04 import key

NY = ZoneInfo("America/New_York")


def renew(case, patch):
    from apps.hardware_requests import workflow
    from apps.hardware_requests.models import PublicToolLoan
    from tests.hardware_requests.loan_policy_helpers import setup_loan
    from tests.return_helpers import make_member
    space, _member, _membership, _product, loan, policy, _client = setup_loan("r32d-renew")
    space.timezone, space.opening_hours = "America/New_York", {}
    space.save(update_fields=["timezone", "opening_hours"])
    policy.loan_renewal_days = 1
    policy.save(update_fields=["loan_renewal_days"])
    staff = make_member("r32d-renew-sm", space)
    old_due = datetime.combine(case.date - timedelta(days=1), time(12, 0), tzinfo=NY)
    new_due = datetime.combine(case.date, time(12, 0), tzinfo=NY)
    type(loan).objects.filter(pk=loan.pk).update(return_due_at=old_due)
    PublicToolLoan.objects.filter(request=loan).update(due_at=old_due)
    freeze(patch, old_due - timedelta(hours=3))
    loan.refresh_from_db()
    workflow.renew_loan(staff, loan, staff=True)
    loan.refresh_from_db()
    assert loan.return_due_at == new_due and loan.renewal_count == 1, (case.name, loan.return_due_at, new_due)
    assert PublicToolLoan.objects.get(request=loan).due_at == new_due, case.name
    if case.name in ("spring", "fall"):
        utc = lambda value: value.astimezone(UTC)
        assert utc(new_due) - utc(old_due) == timedelta(hours=23 if case.name == "spring" else 25), case.name


_T = key("hardware_requests.tasks_loans", "sweep_loan_pickups_task")
CASES = {
    key("hardware_requests.renewal_workflow", "renew_loan"): renew,
    _T: composite(
        _T,
        (("apps.hardware_requests.request_lifecycle", "expire_due_requests", "apps/hardware_requests/request_lifecycle.py::expire_due_requests"),
         ("apps.hardware_requests.pickup_reminders", "remind_expiring_pickups", "apps/hardware_requests/pickup_reminders.py::remind_expiring_pickups")),
        expect=lambda result: result == 1),
}
DATABASE_CASES = {key("hardware_requests.renewal_workflow", "renew_loan")}
