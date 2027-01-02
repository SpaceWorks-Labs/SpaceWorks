"""Distinguish calendar report filters from rolling scheduler instants.

A calendar range remembers the dates it was built from (`labels`), because reading `.date()` off its
bounds gives the UTC day of a tenant's local midnight -- the wrong date for any zone ahead of UTC.
Every reader that needs the covered calendar days goes through `range_days`.
"""
from datetime import timedelta, timezone


class CalendarDateRange(tuple):
    """Calendar labels represented as datetimes for existing report builders."""

    def __new__(cls, bounds, labels=None):
        self = super().__new__(cls, bounds)
        self.labels = None if labels is None else tuple(labels)
        return self


def elapsed(start, end):
    """The real time between two instants. Python subtracts two datetimes of one zone by their wall clocks,
    which is an hour off across a summer-time change; UTC is not."""
    return end.astimezone(timezone.utc) - start.astimezone(timezone.utc)


def range_days(date_range):
    """``(first_day, end_day)``: the first covered date and the EXCLUSIVE end date; a missing bound is None.

    A calendar range returns the dates it was built from. Rolling windows are explicit aware instants
    (scheduler ``now - timedelta``), so their day is the UTC accounting day; the exclusive end is the
    day after the last instant inside the window, which keeps a window ending mid-day counting that day.
    """
    if not date_range:
        return None, None
    if getattr(date_range, "labels", None) is not None:
        return date_range.labels
    start, end = date_range
    first = None if start is None else start.date()
    end_day = None if end is None else (end - timedelta(microseconds=1)).date() + timedelta(days=1)
    return first, end_day
