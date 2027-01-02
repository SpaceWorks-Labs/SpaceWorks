"""Round 19 shared worlds (decision 760 rules; D04 round 19): a tuple-mode variant of the r5 ``liveness`` builder, built in a NON-UTC space.

``stored(operation, checks, call, ...)``  like ``round11_r5_world.liveness`` but a check's mode may be a custom ``(end-1us, end, end+1us)`` tuple of
booleans (a function whose window has TWO stored instants, e.g. a lookback and a due instant), ``maker`` may return rows whose instant columns are
stamped (the row is refetched so the attribute the function reads is the stored one), and ``prepare(patch)`` runs once per check.
``fresh(model, field)``  a maker that refetches the stamped row.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world, stamp
from tests.census.round11_r5_world_census_D04 import MODES, freeze, ids, make, tenants
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)


def probes(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def refetched(maker):
    """Wrap a ``make(...)`` maker so the returned row carries the STORED (stamped) instants."""
    def build(tenant, value):
        row = maker(tenant, value)
        row.refresh_from_db()
        return row
    return build


def with_stamps(maker, **columns):
    """After ``maker`` creates the row, stamp extra columns (``f(tenant, value)`` or a literal) and refetch it."""
    def build(tenant, value):
        row = maker(tenant, value)
        stamp(row, **{name: (given(tenant, value) if callable(given) else given) for name, given in columns.items()})
        row.refresh_from_db()
        return row
    return build


def stored(operation, checks, call, *, scoped=True, flag=False, per_probe=False, expect=None, prepare=None, clock=freeze):
    """Adapter for ``operation`` (see module doc); ``checks`` rows are ``(maker, mode_or_tuple, lag)``."""
    def exercise(invoke, case, patch):
        end = case.bounds[1]
        for maker, mode, lag in checks:
            own, other = tenants(mk_world(case))
            if prepare:
                prepare(patch)
            value = end - (lag() if callable(lag) else lag)
            stored_row = None if per_probe else maker(own, value)
            foreign = maker(other, value) if scoped and not per_probe else None
            for at, present in zip((end - EDGE, end, end + EDGE), mode if isinstance(mode, tuple) else MODES[mode], strict=True):
                row = maker(own, value) if per_probe else stored_row
                clock(patch, at)
                got = ids(call(invoke, own, at, row))
                identity = expect(row) if expect else row.pk
                if flag:
                    got = {identity} if got else set()
                assert (identity in got) is present, (operation, mode, case.name, at)
                if foreign is not None:
                    assert (expect(foreign) if expect else foreign.pk) not in got, (operation, "foreign tenant", at)
    return callable_case(operation, exercise)


def plain(operation, run):
    """Adapter for a row whose function has no ``callable_case`` shape (a closure, a command): ``run(case, patch)``."""
    return lambda scenario, patch: run(scenario, patch)


__all__ = ["DAY", "NS", "EDGE", "MODES", "freeze", "make", "mk_world", "probes", "refetched", "stamp", "stored", "plain",
           "tenants", "with_stamps"]
