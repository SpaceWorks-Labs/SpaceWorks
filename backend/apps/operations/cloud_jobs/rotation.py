"""Turns for scheduled sweeps that take a bounded batch of due rows.

A sweep that always takes the first N due rows stops moving when those N fail, or have nothing to
do, on every run: the rows behind them are never reached. Each run here starts after the last row
the previous run took and comes round to the start, so every due row gets its turn.

The place is kept in the shared cache. It is only a hint: when it is lost, the next run starts from
the first row again. The rows themselves stay the durable work.
"""
from django.core.cache import cache
from django.utils import timezone

from . import bounded


POSITION_SECONDS = 30 * 24 * 3600  # a lost position only restarts the round


def _key(label):
    return f"sweep-turn:{label}"


def take(rows, label, limit, *, field="pk"):
    """Up to `limit` values of the unique column `field`, beginning after the last run's batch."""
    after = cache.get(_key(label))
    rows = rows.order_by(field)
    ahead = rows if after is None else rows.filter(**{f"{field}__gt": after})
    values = list(ahead.values_list(field, flat=True)[:limit])
    if after is not None and len(values) < limit:
        values += rows.filter(**{f"{field}__lte": after}).values_list(field, flat=True)[:limit - len(values)]
    if values:
        cache.set(_key(label), values[-1], timeout=POSITION_SECONDS)
    return values


def batch(rows, label, limit):
    """The same batch as a queryset of the rows."""
    return rows.filter(pk__in=take(rows, label, limit)).order_by("pk")


def turn(rows, label, limit):
    """`batch` for a loop over `bounded.page`, which keeps its own cursor inside a free chunk."""
    return rows.order_by("pk")[:limit] if bounded.active() else batch(rows, label, limit)


def hour():
    return int(timezone.now().timestamp() // 3600)


def hourly(found, limit):
    """The whole list for a sweep that runs once an hour and handles `limit` of it. When there is more, each
    hour starts one batch further on. It keeps nothing, so it also works for a list that is no queryset."""
    start = hour() * limit % len(found) if len(found) > limit else 0
    return found[start:] + found[:start]


def untried_first(found, label, *, key):
    """Each row of a list, in the list's order: first those no run took yet, then those tried longest ago. So a new row
    never waits for the ones that keep failing. A row counts as tried when the caller comes back for the next one."""
    if not found:
        return
    tried = cache.get(_key(label)) or {}
    present = {key(row) for row in found}
    tried = {name: run for name, run in tried.items() if name in present}
    this_run = max(tried.values(), default=0) + 1
    before = dict(tried)
    try:
        for row in sorted(found, key=lambda row: before.get(key(row), 0)):
            yield row
            tried[key(row)] = this_run
    finally:
        cache.set(_key(label), tried, timeout=POSITION_SECONDS)


def shift(label, size):
    """0, 1, 2 ... `size` - 1 on successive runs: which of a few groups goes first."""
    if size < 2:
        return 0
    step = (cache.get(_key(label)) or 0) + 1
    cache.set(_key(label), step, timeout=POSITION_SECONDS)
    return (step - 1) % size
