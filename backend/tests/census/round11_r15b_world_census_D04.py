"""Round 15 lane B (decisions 760, 898) shared helpers.

``composite(function_key, calls)`` is the multi-call sibling of the reviewed thin-wrapper adapter (``d04_delegation.thin_wrapper`` + ``d04_family.delegation_adapter``):
a Celery task that does nothing but run SEVERAL already-proven services in a row. It is credited only when, re-derived from the CURRENT source on every run,

* the task body reads no clock of its own (no ``timezone`` / ``datetime`` / ``date`` / ``now`` / ``localdate`` / ``timedelta`` / ``to_local`` name at all),
* every service it calls is either itself a registered census proof (``registry.CASES``) or not a time-bearing census operation at all (``not in by_key``), and
* running the task for real, with each callee replaced by a recorder, calls every callee exactly once and never reads ``timezone.now``.

A callee that loses its proof, a task that grows a clock, or a task that stops calling a callee turns the row red again.
"""
import ast
from importlib import import_module
from types import SimpleNamespace as NS

from django.utils import timezone

from tests.census.adapters import d04_delegation as delegation

CLOCK_NAMES = frozenset({"timezone", "datetime", "date", "now", "localdate", "timedelta", "to_local", "today", "time"})


def _body_names(function_key):
    path, name = function_key.split("::")
    function = delegation.top_level_function(delegation.tree_of(path), name)
    assert function is not None, function_key
    names = {node.id for node in ast.walk(function) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(function) if isinstance(node, ast.Attribute)}
    return names


def composite(function_key, calls, expect=None, args=(), returns=None):
    """``calls``: ((patch_module, attr, census_key_or_None), ...). ``expect(results)`` checks the task's return value; ``args``: the task's own parameters."""
    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        assert delegation.is_task(delegation.top_level_function(delegation.tree_of(function_key.split("::")[0]), function_key.split("::")[1])), function_key
        assert not (_body_names(function_key) & CLOCK_NAMES), (function_key, _body_names(function_key) & CLOCK_NAMES)
        seen, clock = [], []
        for index, (module, attr, census_key) in enumerate(calls, start=1):
            if census_key is not None:
                assert census_key in registry.CASES, (function_key, census_key)
            patch.setattr(import_module(module), attr, lambda *a, _i=index, **k: seen.append(_i) or (_i if returns is None else returns))
        patch.setattr(timezone, "now", lambda: clock.append(1) or scenario.now)
        path, name = function_key.split("::")
        task = getattr(import_module(path.removesuffix(".py").replace("/", ".")), name)
        result = getattr(task, "run", task)(*args)
        assert seen == list(range(1, len(calls) + 1)), (function_key, seen)
        assert clock == [], function_key
        if expect is not None:
            assert expect(result), (function_key, result)
    return run


def space_of(scenario, **extra):
    """A throw-away stand-in for a tenant row in the scenario's New York zone."""
    return NS(**{**vars(scenario.space()), **extra})


def thin(function_key):
    """The reviewed thin-wrapper adapter applied to a task that lives in a file the family does not scan (its name has no ``task``).

    The wrapper's target must not be a time-bearing census operation (it is then a clock-free forwarder), re-checked at run time."""
    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        from tests.census.adapters.d04_family import delegation_adapter
        found = delegation.thin_wrapper(function_key)
        assert found is not None, function_key
        assert found.target not in {operation.key for operation in registry.census()[0]}, found.target
        delegation_adapter(found)(scenario, patch)
    return run


def composite_beat(task, function_key, calls, expect=None, returns=None):
    """Beat reference of a task that is not itself a census operation: it must resolve to ``function_key``, whose body is clock-free
    and runs only the listed callees (each a registered proof or a non-time operation). ``calls``: ((module, attr, census_key|None), ...)."""
    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        assert delegation.beat_function(task) == function_key, task
        run_calls = composite(function_key, calls, expect=expect, returns=returns)
        run_calls(scenario, patch)
    return run
