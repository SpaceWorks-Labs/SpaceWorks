"""Round 24B shared helpers (decisions 627, 760, 996): a data-driven "stamp the call instant" prover.

Shape: a state-changing function writes ``timezone.now()`` into a stored column (audit stamp, lease start, retry due, completion time).
No tenant calendar day is involved, so the proof is an ELAPSED-instant one: at three clocks around the New York day end (``end - 1us``,
``end``, ``end + 1us``) a FRESH row is built, the REAL function runs under the frozen clock, and the stored column must equal the clock.
A function that read the UTC day, or rounded to a date, would store a different instant in at least one scenario.
"""
from datetime import timedelta
from importlib import import_module

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp  # noqa: F401 (re-exported to shards)
from tests.census.round11_r5_world_census_D04 import freeze, tenants  # noqa: F401 (re-exported to shards)
from tests.census.scenarios_census_D04 import EDGE, key  # noqa: F401 (re-exported to shards)

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def edges(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def stamps(operation, build, call, read, *, setup=None):
    """Adapter for ``operation``: ``build(case, end)`` makes a fresh row, ``call(invoke, row, at)`` runs it, ``read(row)`` returns the stamped value."""
    def exercise(invoke, case, patch):
        end, probes = edges(case)
        if setup:
            setup(case, patch)
        for at in probes:
            row = build(case, end)
            freeze(patch, at)
            call(invoke, row, at)
            assert read(row) == at, (operation, case.name, at, read(row))
    return callable_case(operation, exercise)


def reread(model_path, column):
    """``read`` helper: the column of the persisted row, fetched fresh."""
    module, _, name = model_path.rpartition(".")

    def read(row):
        return getattr(getattr(import_module(module), name).objects.get(pk=row.pk), column)
    return read


CASES = {}  # the loader skips an empty group; this module registers nothing itself
DATABASE_CASES = set()
