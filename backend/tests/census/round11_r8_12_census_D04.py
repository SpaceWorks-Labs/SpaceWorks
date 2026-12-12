"""Round 11 round-8 shard 12 (decision 832): reminder-ladder DISCOVERY sources (loans, bookings) from ONE table.

Both are generators ``discover(makerspace, now, limit, local_tz)`` yielding one ``ReminderSubject`` per subject whose next step
is due; the subject starts with the row id. ``liveness`` clock ``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day:

* ``loan_reminders._discover``  an issued loan is reminded once ``return_due_at + offset <= now`` (``due_lte``): the borrower
  ladder has offset 0 (stored at ``end``), the escalation ladder offset +1 day (stored at ``end - 1d``)
* ``bookings.reminders.discover_booking_reminders``  a confirmed booking is announced while ``starts_at > now`` (``live_gt``)
  and ``starts_at <= now + 24h`` (the lead, ``due_lte`` stored at ``end + 24h``)
"""
from datetime import timedelta

from tests.census.round11_r8_04_census_D04 import _booking
from tests.census.round11_r8_world_census_D04 import ZERO, liveness, loan
from tests.census.scenarios_census_D04 import key

LEAD = timedelta(hours=24)


def _policy(tenant):
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    MakerspaceLoanPolicy.objects.update_or_create(
        makerspace=tenant.space, defaults={"loan_reminder_offsets_hours": [0], "loan_escalate_overdue_days": 1})


def _borrower(tenant, value):
    _policy(tenant)
    row = loan(tenant, value)
    row.kind = "borrower"
    return row


def _escalation(tenant, value):
    row = _borrower(tenant, value)
    row.kind = "escalation"
    return row


def _ids(subjects):
    return {int(item.subject.split(":", 1)[0]) for item in subjects}


def _loan_ladder(invoke, tenant, at, row):
    return _ids(invoke(tenant.space, at, 100, None, kind=row.kind, source="census." + row.kind))


def _announce(tenant, value):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=tenant.space.pk).update(booking_reminder_lead_hours=[24])
    tenant.space.refresh_from_db()
    return _booking(tenant, value, starts_at=value, ends_at=value + timedelta(hours=1))


def _booking_ladder(invoke, tenant, at, row):
    return _ids(invoke(tenant.space, at, 100, None))


_TABLE = (
    ("hardware_requests.loan_reminders", "_discover",
     ((_borrower, "due_lte", ZERO), (_escalation, "due_lte", timedelta(days=1))), _loan_ladder),
    ("bookings.reminders", "discover_booking_reminders",
     ((_announce, "live_gt", ZERO), (_announce, "due_lte", -LEAD)), _booking_ladder),
)

CASES = {}
for _module, _name, _checks, _call in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call)
DATABASE_CASES = set(CASES)
