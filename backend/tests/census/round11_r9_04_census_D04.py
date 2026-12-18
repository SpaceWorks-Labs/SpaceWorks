"""Round 11 round-9 shard 04 (decision 832): a guest-pass window read at the default clock, and a maintenance reminder day.

* ``machines.induction.guest_pass_window``  called WITHOUT ``at`` it asks ``active_pass_for`` at ``timezone.now()``: a pass
  covers ``valid_from <= now`` (``due_lte``) and ``now < valid_until`` (``live_gt``), a revoked one never (the same rules
  ``guest_pass_queries.active_pass_for`` proves with an explicit ``at``, here read through the wrapper's own clock)
* ``maintenance.reminders.reminder_time``  the reminder instant is the LOCAL midnight of ``next_due - lead days`` (due soon)
  or ``next_due + grace + 1 days`` (overdue) in the space's own zone: across the spring / fall days the two ends sit on
  different UTC offsets, so a fixed-offset or UTC-midnight rule would be an hour off. The oracle is a ``zoneinfo``
  midnight built from literals; a zero lead window means no due-soon reminder at all.
"""
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r8_08_census_D04 import _PASS
from tests.census.round11_r8_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key

NEW_YORK = ZoneInfo("America/New_York")


def _default_clock_pass(invoke, tenant, at, row):
    found = invoke(row.holder, tenant.space)
    return [found.pk] if found else []


def midnight(day):
    return datetime.combine(day, time.min, tzinfo=NEW_YORK).astimezone(UTC)


def reminder_day(invoke, case, patch):
    from apps.maintenance import reminders
    space, due = case.space(), case.date
    schedule = NS(machine=NS(machine_type_id=1), next_due=due)
    for lead, grace in ((3, 2), (7, 0)):
        patch.setattr(reminders, "policy_values",
                      lambda makerspace, type_id, lead=lead, grace=grace: {"reminder_lead_days": lead, "grace_days": grace})
        assert invoke(space, schedule, "due_soon") == midnight(due - timedelta(days=lead)), (case.name, lead)
        assert invoke(space, schedule, "overdue") == midnight(due + timedelta(days=grace + 1)), (case.name, grace)
    patch.setattr(reminders, "policy_values", lambda makerspace, type_id: {"reminder_lead_days": 0, "grace_days": 0})
    assert invoke(space, schedule, "due_soon") is None
    assert invoke(space, schedule, "overdue") == midnight(due + timedelta(days=1))


_GUEST = key("machines.induction", "guest_pass_window")
_REMINDER = key("maintenance.reminders", "reminder_time")
CASES = {_GUEST: liveness(_GUEST, _PASS, _default_clock_pass, scoped=False),
         _REMINDER: callable_case(_REMINDER, reminder_day)}
DATABASE_CASES = {_GUEST}
