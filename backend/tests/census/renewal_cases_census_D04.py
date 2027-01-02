"""Real membership, donation and maintenance calendar arithmetic at every edge."""
from datetime import timedelta, timezone
from types import SimpleNamespace as NS

from tests.census.scenarios_census_D04 import EDGE, instant, key


def plan_for(case):
    return NS(makerspace=case.space(), interval="monthly", custom_days=1,
              Interval=NS(MONTHLY="monthly", YEARLY="yearly"), plan_type="rolling",
              fixed_end_date=case.date, renewal_grace_days=1, effective_grace_days=1, late_renewal="backdate")


def term(case, patch, name):
    from apps.makerspaces import membership_plan_types as module
    from apps.makerspaces.local_time import to_local
    plan, (start, end) = plan_for(case), case.bounds
    local = to_local(plan.makerspace, start)
    function = getattr(module, name)
    if name in {"interval_end", "term_end"}:
        assert function(plan, local).astimezone(timezone.utc) == instant(case.rolling_month)
        plan.interval = "yearly"
        assert function(plan, local).astimezone(timezone.utc) == instant(case.rolling_year)
        plan.interval = "custom"
        assert function(plan, local).astimezone(timezone.utc) == end
        if name == "term_end":
            plan.plan_type = "fixed_end"
            assert function(plan, local) == end
            plan.plan_type = "financial_year"
            assert function(plan, local) == instant(
                "2024-04-01T04:00Z" if case.date.month < 4 else "2025-04-01T04:00Z")
    elif name == "in_staff_grace":
        row = NS(plan=plan, ends_at=start, grace_until=end)
        assert [function(row, at) for at in (start, start + EDGE, end, end + EDGE)] == [False, True, True, False]
    elif name == "late_renewal_start":
        predecessor = NS(ends_at=local)
        assert function(plan, predecessor, case.now) == local
        plan.late_renewal = "payment_day"
        assert function(plan, predecessor, case.now) == case.now


def renewal_grace(case, patch):
    from apps.makerspaces import membership_renewals as module
    plan = plan_for(case)
    row = NS(plan=plan, membership=NS(makerspace=plan.makerspace),
             ends_at=case.bounds[0], grace_until=None)
    patch.setattr(module, "automatic", lambda term: True)
    assert module.grace_end(row).astimezone(timezone.utc) == case.bounds[1]
    row.grace_until = case.bounds[1] + timedelta(hours=2)
    assert module.grace_end(row) == row.grace_until
    row.grace_until = None
    patch.setattr(module, "automatic", lambda term: False)
    assert module.grace_end(row) == row.ends_at


def monthly_summary(case, patch):
    from apps.makerspaces import membership_summary as module
    patch.setattr(module.timezone, "now", lambda: case.now)
    assert module._first_of_next_month(case.space()) == instant(case.next_month)


def maintenance(case, patch):
    from apps.maintenance.recurrence import next_due_after_completion
    schedule = NS(machine=NS(makerspace=case.space()), interval_days=1, anchor="completion", next_due=case.date)
    assert next_due_after_completion(schedule, case.now) == case.date + timedelta(days=1)
    schedule.anchor, schedule.interval_days = "calendar", 7
    assert next_due_after_completion(schedule, case.now) == case.date + timedelta(days=7)
    schedule.next_due = case.date - timedelta(days=14)
    assert next_due_after_completion(schedule, case.now) == case.date + timedelta(days=7)


def pledge(case, patch):
    from apps.payments.donations.pledges import next_period
    expected = {"spring": "2024-04-10", "fall": "2024-12-03", "month_end": "2024-02-29",
                "leap_end": "2024-03-29", "year_end": "2025-01-31"}
    assert next_period(case.date, "monthly").isoformat() == expected[case.name]
    yearly = {"spring": "2025-03-10", "fall": "2025-11-03", "month_end": "2025-01-31",
              "leap_end": "2025-02-28", "year_end": "2025-12-31"}
    assert next_period(case.date, "yearly").isoformat() == yearly[case.name]


def maintenance_reminder(case, patch):
    from apps.maintenance.reminders_subjects import due_at
    # Independently specified bounds on the target due day, including 23/25h days.
    start, _end = case.bounds
    assert due_at(case.space(), NS(next_due=case.date + timedelta(days=1)), "due_soon") == start
    assert due_at(case.space(), NS(next_due=case.date - timedelta(days=1)), "overdue") == start


def bind(name):
    def run(case, patch):
        term(case, patch, name)
    return run


CASES = {
    **{key("makerspaces.membership_plan_types", name): bind(name) for name in (
        "interval_end", "term_end", "in_staff_grace", "late_renewal_start")},
    key("makerspaces.membership_renewals", "grace_end"): renewal_grace,
    key("makerspaces.membership_summary", "_first_of_next_month"): monthly_summary,
    key("maintenance.recurrence", "next_due_after_completion"): maintenance,
    key("maintenance.reminders_subjects", "due_at"): maintenance_reminder,
    key("payments.donations.pledges", "next_period"): pledge,
}
