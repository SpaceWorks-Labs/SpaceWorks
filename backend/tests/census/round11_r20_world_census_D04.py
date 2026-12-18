"""Round 20 shared helpers (decision 760 rules; D04 round 20): premise-checked clock-free rows and date-parameter probes.

* ``clock_free(path, tail)``   adapter whose PREMISE is re-read from the CURRENT source on every run: the function's own body (nested functions excluded) has
                               no clock/date call, no date-arithmetic attribute and reads no clock-named name. An edit that adds one turns the row red.
* ``premise_entry(...)``       ``(operation key, adapter)``: the premise plus an optional executable behaviour assertion, evaluated at the five scenarios.
* ``probes(case)``             ``(start, end, (end-1us, end, end+1us))`` of the scenario's New York local day.
"""
import ast

from tests.census.adapters.d04_recordonly import CLOCK_PARAMS, CLOCK_READS, TEMPORAL_ATTRS, find_function, own_nodes
from tests.census.inventory_census_D04 import TIME_CALLS, dotted
from tests.census.scenarios_census_D04 import EDGE, key


def probes(case):
    start, end = case.bounds
    return start, end, (end - EDGE, end, end + EDGE)


def clock_free(path, tail):
    """Adapter: the function's own body is demonstrably free of any clock, calendar or window arithmetic."""
    def run(scenario, patch):
        function = find_function(path, tail)
        assert function is not None, (path, tail)
        for node in own_nodes(function):
            if isinstance(node, ast.Call):
                called = (dotted(node.func) or "").rsplit(".", 1)[-1]
                assert called not in TIME_CALLS and called not in CLOCK_READS, (path, tail, called)
            if isinstance(node, ast.Attribute):
                assert node.attr not in TEMPORAL_ATTRS, (path, tail, node.attr)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                assert node.id not in CLOCK_PARAMS, (path, tail, node.id)
    return run


def premise_entry(module, tail, behaviour=None):
    """``(key, adapter)`` for ``apps/<module path>.py::tail``: the clock-free premise, then ``behaviour(scenario, patch)`` if given."""
    path = "apps/" + module.replace(".", "/") + ".py"
    premise = clock_free(path, tail)

    def run(scenario, patch):
        premise(scenario, patch)
        if behaviour is not None:
            behaviour(scenario, patch)
    return key(module, tail), run


def resolve(module, tail):
    """The live function or property getter ``tail`` of ``module`` (class-owned tails are ``Class.name``)."""
    from importlib import import_module
    value = import_module("apps." + module)
    for part in tail.split("."):
        value = getattr(value, part)
    return getattr(value, "fget", value)
