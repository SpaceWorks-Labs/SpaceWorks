"""Data-driven instant-boundary driver (decision 760): one loop, many table entries.

A table entry names the real operation and supplies ``reset`` (put the persisted row back to its
boundary state before EVERY probe, because an accepted call mutates it), ``call`` (invoke the real
function at the instant) and the expected outcome at ``end - 1us``, ``end`` and ``end + 1us``. The
outcome is the literal word ``ok`` (the operation proceeded) or ``refused`` (it raised one of the
entry's refusal types or returned the entry's refusal value); expected words are written by hand
from the documented contract, never derived from the product. ``after`` may assert what an accepted
call stored (an exact instant, not a day).
"""
from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


@dataclass(frozen=True)
class Entry:
    module: str
    name: str
    prepare: object          # (case) -> ctx
    reset: object            # (ctx) -> None
    call: object             # (invoke, ctx, at) -> value
    expected: tuple          # outcome at end-EDGE, end, end+EDGE
    refusals: tuple = ()     # exception types that mean "refused"
    refused_value: object = "unset"  # a returned value that means "refused"
    after: object = None     # (ctx, at, outcome, value) -> None
    database: bool = True

    @property
    def operation(self):
        return key(self.module, self.name)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def run_entry(entry, case, invoke, patch):
    ctx = entry.prepare(case)
    ctx.patch = patch
    end = case.bounds[1]
    for at, expected in zip((end - EDGE, end, end + EDGE), entry.expected, strict=True):
        entry.reset(ctx)
        freeze(patch, at)
        try:
            value = entry.call(invoke, ctx, at)
            outcome = "refused" if entry.refused_value != "unset" and value == entry.refused_value else "ok"
        except entry.refusals as error:  # noqa: PERF203
            value, outcome = error, "refused"
        assert outcome == expected, (entry.operation, case.name, at, outcome)
        if entry.after is not None:
            entry.after(ctx, at, outcome, value)


def register(entries):
    """(CASES, DATABASE_CASES) for a table of entries."""
    def adapter(entry):
        return callable_case(entry.operation, lambda invoke, scenario, patch: run_entry(entry, scenario, invoke, patch))
    cases = {entry.operation: adapter(entry) for entry in entries}
    assert len(cases) == len(entries)
    return cases, {entry.operation for entry in entries if entry.database}
