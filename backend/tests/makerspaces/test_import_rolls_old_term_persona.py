"""persona-fx-membership F4: an old start date with no end opens the period running now, not a lapsed one."""
from datetime import datetime, timezone

from apps.makerspaces.membership_import_accept import current_period_start
from apps.makerspaces.membership_plan_types import PlanType, interval_end
from apps.makerspaces.models import Makerspace, MembershipPlan

NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
OLD = datetime(2022, 3, 1, 0, tzinfo=timezone.utc)


def test_a_monthly_plan_starts_in_the_running_period():
    space = Makerspace(timezone="UTC")
    plan = MembershipPlan(interval=MembershipPlan.Interval.MONTHLY, plan_type=PlanType.ROLLING)
    start = current_period_start(plan, space, OLD, NOW)
    assert (start.year, start.month, start.day) == (2026, 12, 1)
    assert interval_end(plan, start) > NOW


def test_other_plan_types_and_current_starts_are_kept():
    space = Makerspace(timezone="UTC")
    lifetime = MembershipPlan(interval=MembershipPlan.Interval.MONTHLY, plan_type=PlanType.LIFETIME)
    assert current_period_start(lifetime, space, OLD, NOW) == OLD
    rolling = MembershipPlan(interval=MembershipPlan.Interval.YEARLY, plan_type=PlanType.ROLLING)
    recent = datetime(2026, 11, 2, 0, tzinfo=timezone.utc)
    assert current_period_start(rolling, space, recent, NOW) == recent
