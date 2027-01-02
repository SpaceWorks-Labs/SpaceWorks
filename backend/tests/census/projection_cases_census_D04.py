"""Month filters, recurring delivery, provider resets and quiet-hour boundaries."""
from datetime import time, timedelta, timezone
from django.db.models import Q

from tests.census.scenarios_census_D04 import instant, key


def public_month(case, patch):
    from apps.inventory import public_stats_hardware as module
    from django.utils import timezone as clock
    patch.setattr(module.timezone, "now", lambda: case.now)
    starts = {"spring": "2024-03-01T05:00Z", "fall": "2024-11-01T04:00Z",
              "month_end": "2024-01-01T05:00Z", "leap_end": "2024-02-01T05:00Z",
              "year_end": "2024-12-01T05:00Z"}
    with clock.override("UTC"):
        assert module._current_month_window(case.space()) == (
            instant(starts[case.name]), instant(case.next_month) - timedelta(hours=8))


class EmptyCalendar:
    def __init__(self):
        self.filters = []

    def filter(self, *conditions, **kwargs):
        self.filters.append((conditions, kwargs))
        return self

    def order_by(self, *fields):
        assert fields == ("starts_at", "pk")
        return self

    def __getitem__(self, value):
        assert value == slice(None, 200, None)
        return []


def presence_calendar(case, patch):
    from apps.presence import public_feed as module
    from django.utils import timezone as clock
    rows = EmptyCalendar()
    patch.setattr(module, "module_enabled", lambda space, module: True)
    patch.setattr(module, "listed_events", lambda space: rows)
    starts = {"spring": "2024-03-01T05:00Z", "fall": "2024-11-01T04:00Z",
              "month_end": "2024-01-01T05:00Z", "leap_end": "2024-02-01T05:00Z",
              "year_end": "2024-12-01T05:00Z"}
    with clock.override("UTC"):
        value = module.calendar_events(case.space(), now=case.now)
    # Decided 2026-12-26: the end is exclusive, and an event without a length belongs to the day it starts.
    start = instant(starts[case.name])
    window = Q(starts_at__lt=instant(case.next_month) - timedelta(hours=8)) & (
        Q(ends_at__gt=start) | Q(starts_at__gte=start))
    assert rows.filters == [((window,), {})]
    assert value == {"month": case.day[:7], "events": [], "live": []}


def cadence(case, patch, name):
    from apps.operations import models_report_schedules as module
    start, end = case.bounds
    if name == "step_cadence":
        assert module.step_cadence(start, "daily", makerspace=case.space()) == end
        assert module.step_cadence(start, "weekly", makerspace=case.space()) == end + timedelta(days=6)
        assert module.step_cadence(start, "monthly", makerspace=case.space()) == instant(case.rolling_month)
    else:
        assert module.advance_next_run(start, "daily", end, makerspace=case.space()) == end + timedelta(days=1)
        assert module.advance_next_run(start, "daily", end - timedelta(microseconds=1), makerspace=case.space()) == end


def quiet_clock(case, patch):
    from apps.integrations.quiet_hours import next_wall_time
    expected = {"spring": "2024-03-10T06:30Z", "fall": "2024-11-03T06:30Z",
                "month_end": "2024-01-31T06:30Z", "leap_end": "2024-02-29T06:30Z",
                "year_end": "2024-12-31T06:30Z"}
    assert next_wall_time(case.space(), case.bounds[0], time(1, 30)) == instant(expected[case.name])
    assert next_wall_time(case.space(), case.now, time(1, 30)) == case.bounds[1] + timedelta(minutes=90)


def provider_reset(case, patch):
    from apps.integrations.mail_providers.budget import reset_at
    assert reset_at(case.bounds[0], case.space().timezone).astimezone(timezone.utc) == case.bounds[1]
    assert reset_at(case.now, case.space().timezone, monthly=True).astimezone(timezone.utc) == (
        instant(case.next_month) - timedelta(hours=8))


def bind(name):
    def run(case, patch):
        cadence(case, patch, name)
    return run


CASES = {
    key("inventory.public_stats_hardware", "_current_month_window"): public_month,
    key("presence.public_feed", "calendar_events"): presence_calendar,
    **{key("operations.models_report_schedules", name): bind(name) for name in ("step_cadence", "advance_next_run")},
    key("integrations.quiet_hours", "next_wall_time"): quiet_clock,
    key("integrations.mail_providers.budget", "reset_at"): provider_reset,
}
