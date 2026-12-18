"""Shared helpers for the lane-``ad`` round-11 shards (decision 760): shape builders driven by a table.

Two shapes live here. An object shape runs a real function over plain stand-in objects with the clock frozen or
injected at ``end - 1us``, ``end`` and ``end + 1us`` of the New York scenario day (the next local midnight, a
different instant from the UTC midnight in all five scenarios); a world shape is the same with a persisted row.
A table entry is ``(module, name, probes)`` and ``probes(case, patch)`` yields ``(args, kwargs, expected, pick)``
with literal expectations; ``pick`` maps the real result to the compared value (``None`` = the result itself).
"""
from datetime import timedelta

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def edges(case):
    end = case.bounds[1]
    return (end - EDGE, end, end + EDGE)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def run_probes(operation, probes):
    def exercise(invoke, scenario, patch):
        count = 0
        for args, kwargs, expected, pick in probes(scenario, patch):
            if isinstance(expected, type) and issubclass(expected, BaseException):
                try:
                    invoke(*args, **kwargs)
                except expected:
                    count += 1
                    continue
                raise AssertionError((operation, args, "expected refusal", expected))
            result = invoke(*args, **kwargs)
            got = pick(result) if pick else result
            assert got == expected, (operation, args, got, expected)
            count += 1
        assert count > 0, (operation, "empty witness matrix")
    return exercise


def register(table):
    """Every row of a shape registered at once from its table."""
    cases = {}
    for module, name, probes in table:
        operation = key(module, name)
        cases[operation] = callable_case(operation, run_probes(operation, probes))
    return cases
