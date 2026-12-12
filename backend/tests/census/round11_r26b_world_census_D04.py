"""Round 26B shared helpers (decisions 627, 760, 996): a COLUMN differential prover for cumulative report builders.

Round 24B left the membership reports out because a probe at ``start - 1us`` changes a CUMULATIVE column (``active_members``), so the whole-output
half-open differential of round 22B cannot hold. The premise is not "no proof is possible" but "the proof must be made per column": a report row
holds several columns with DIFFERENT, independently stated inclusion rules, and each one is checked against its own rule.

``column_case(operation, call, view, makers, probes)``: for every maker, one persisted row is created at each probe instant, the REAL builder is run
before and after each insertion, ``view(result)`` flattens the output into ``{column: value}`` and each column must change exactly as its tuple says.
The expectation tuples are written from the report's stated definition (an instant comparison), never read back from the product.
A stranger tenant's row at the first probe must leave the own tenant's output untouched.
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp  # noqa: F401 (re-exported to shards)
from tests.census.round11_r22b_world_census_D04 import window_of
from tests.census.round11_r5_world_census_D04 import freeze, tenants  # noqa: F401 (re-exported to shards)
from tests.census.scenarios_census_D04 import EDGE, key  # noqa: F401 (re-exported to shards)

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
IN, OUT = True, False


def day_probes(case):
    """``start - 1us``, ``start``, ``end - 1us``, ``end`` of the scenario's New York local day."""
    start, end = case.bounds
    return (start - EDGE, start, end - EDGE, end)


def column_case(operation, call, view, makers, probes=day_probes, *, calendar=True, foreign=True):
    """``makers``: ``((maker(tenant, at, i), {column: (changes at probe 0, 1, 2, 3)}), ...)``; ``call(invoke, tenant, window, case)`` runs the builder."""
    def exercise(invoke, case, patch):
        window = window_of(case, calendar)
        instants = probes(case)
        for maker, expected in makers:
            own, other = tenants(mk_world(case))
            for i, at in enumerate(instants):
                before = view(call(invoke, own, window, case))
                maker(own, at, i)
                after = view(call(invoke, own, window, case))
                for column, wanted in expected.items():
                    assert (before.get(column) != after.get(column)) is wanted[i], (operation, case.name, column, at, before.get(column), after.get(column))
            if foreign:
                before = view(call(invoke, own, window, case))
                maker(other, instants[1], 0)
                assert view(call(invoke, own, window, case)) == before, (operation, case.name, "foreign tenant leaked")
    return callable_case(operation, exercise)


CASES = {}  # the loader skips an empty group; this module registers nothing itself
DATABASE_CASES = set()
