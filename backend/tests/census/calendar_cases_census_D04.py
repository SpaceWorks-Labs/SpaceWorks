"""Execute the real local-day, opening-hours, loan and fiscal-year functions."""
from datetime import date, timedelta, timezone

from tests.census.scenarios_census_D04 import EDGE, instant, key


def local_day(case, patch, name):
    from apps.makerspaces import local_time as module
    space, (start, end) = case.space(), case.bounds
    function = getattr(module, name)
    if name == "local_day_bounds":
        assert function(space, case.date) == (start, end)
        assert (end - start).total_seconds() == {"spring": 82800, "fall": 90000}.get(case.name, 86400)
    elif name in {"to_local", "local_now"}:
        if name == "local_now":
            from datetime import datetime
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return case.now.astimezone(tz)
            patch.setattr(module, "datetime", Clock)
            value = function(space)
        else:
            value = function(space, case.now)
        assert (value.date(), value.hour, value.minute) == (case.date, 23, 30)
        assert value.astimezone(timezone.utc) == case.now
    elif name in {"_day_intervals", "next_open_interval"}:
        argument = case.date if name == "_day_intervals" else start
        result = function(space, argument)
        assert result == ([(start, end)] if name == "_day_intervals" else (start, end))
    elif name == "is_open":
        space = case.space(hours=True)
        # Dates absent from exceptions default to always open; close adjacent dates.
        space.opening_hours["exceptions"][(case.date + timedelta(days=1)).isoformat()] = []
        space.opening_hours["exceptions"][(case.date - timedelta(days=1)).isoformat()] = []
        assert [function(space, at) for at in (start - EDGE, start, end - EDGE, end)] == [False, True, True, False]


def opening(case, patch, name):
    from apps.makerspaces import opening_hours as module
    space, (start, end) = case.space(hours=True), case.bounds
    space.opening_hours["exceptions"][(case.date - timedelta(days=1)).isoformat()] = []
    space.opening_hours["exceptions"][(case.date + timedelta(days=1)).isoformat()] = []
    function = getattr(module, name)
    if name == "advance_open":
        assert function(space, start, (end - start).total_seconds() / 60) == end
    elif name == "closing_time":
        assert function(space, start) == end
    elif name == "next_opening":
        assert function(space, start - EDGE) == start
        assert function(space, start) == start
    elif name == "previous_close":
        assert function(space, end) == end
        assert function(space, case.now) == case.now


def fiscal(case, patch, name):
    from apps.makerspaces import financial_year as module
    space = case.space()
    expected = ((date(2023, 4, 1), date(2024, 3, 31)) if case.date.month < 4
                else (date(2024, 4, 1), date(2025, 3, 31)))
    value = getattr(module, name)(space, case.now)
    if name == "fy_bounds":
        assert value == expected
    elif name == "fy_label":
        assert value == ("2023-24" if case.date.month < 4 else "2024-25")
    elif name == "fy_start_at":
        assert value == instant("2023-04-01T04:00Z" if case.date.month < 4 else "2024-04-01T04:00Z")
    elif name == "fy_end_at":
        assert value == instant("2024-04-01T04:00Z" if case.date.month < 4 else "2025-04-01T04:00Z")


def loan_due(case, patch, name):
    from apps.hardware_requests import due_policy as module
    space, (start, end) = case.space(hours=True), case.bounds
    # Closed local day followed by a two-hour pickup/return session.
    next_day = case.date + timedelta(days=1)
    space.opening_hours = {"exceptions": {
        case.day: [], next_day.isoformat(): [{"start": "09:00", "end": "11:00"}],
    }}
    next_open = end + timedelta(hours=9)
    function = getattr(module, name)
    if name == "effective_due":
        assert function(space, case.now) == next_open + timedelta(hours=1)
    elif name == "effective_pickup_deadline":
        assert function(space, case.now) == next_open + timedelta(hours=2)
    elif name == "closed_notice":
        assert function(space, case.now) == {"code": "space_closed", "next_open_at": next_open.isoformat()}
    elif name == "_closed_at":
        assert function(space, case.now) is True
        assert function(space, next_open) is False


def bind(function, name):
    def run(case, patch):
        function(case, patch, name)
    return run


CASES = {
    **{key("makerspaces.local_time", name): bind(local_day, name) for name in (
        "to_local", "local_now", "local_day_bounds", "_day_intervals", "is_open", "next_open_interval")},
    **{key("makerspaces.opening_hours", name): bind(opening, name) for name in (
        "advance_open", "closing_time", "next_opening", "previous_close")},
    **{key("makerspaces.financial_year", name): bind(fiscal, name) for name in (
        "fy_bounds", "fy_label", "fy_start_at", "fy_end_at")},
    **{key("hardware_requests.due_policy", name): bind(loan_due, name) for name in (
        "effective_due", "effective_pickup_deadline", "closed_notice", "_closed_at")},
}
