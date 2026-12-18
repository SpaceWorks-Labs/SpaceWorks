"""Generated family proofs (wave 630, round 3): Celery wrappers and Beat references, credited transitively.

``derive_family`` is re-run on every collection from the CURRENT source. A member that stops
matching is simply absent from the returned cases, so the registry's gap list (which is the
inventory minus the cases) shows it again as an ordinary failing gap row. Nothing here is a
blanket certificate (decision 627): each credited operation names its own target.

* Direct members (sweep worlds in ``d04_sweep``, claim worlds in ``d04_claims``) carry real
  persisted proofs.
* A thin wrapper (``d04_delegation.thin_wrapper``) is credited when its target is credited, or when
  the target is not a time-bearing operation of the census at all (it then has no clock to prove).
* A Beat reference is credited when the task function it names is credited.
"""
import ast
from importlib import import_module

from tests.census.adapters import d04_delegation as delegation


def _evaluate(node, env, module):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env[node.id] if node.id in env else getattr(module, node.id)
    coercion = {"bool": bool, "int": int, "str": str}[node.func.id]
    return coercion(_evaluate(node.args[0], env, module))


def delegation_adapter(found):
    """Run the wrapper with its target replaced; the target must receive exactly its own arguments."""
    def run(scenario, patch):
        import inspect

        from django.utils import timezone

        path, name = found.wrapper.split("::")
        module = import_module(path.removesuffix(".py").replace("/", "."))
        task = getattr(module, name)
        if found.task_name:
            assert task.name == found.task_name, found.wrapper
        function = getattr(task, "run", task)
        defaults = {p.name: p.default for p in inspect.signature(function).parameters.values()
                    if p.default is not p.empty}
        passed = {n: object() for n, has_default in found.params if not has_default}
        env = {**defaults, **passed}
        calls, clock, sentinel = [], [], object()

        def fake(*args, **kwargs):
            calls.append((args, kwargs))
            return sentinel

        patch.setattr(import_module(found.patch_module), found.patch_attr, fake)
        # The wrapper adds no clock of its own: the target is the only reader.
        patch.setattr(timezone, "now", lambda: clock.append(1) or scenario.now)
        result = function(**passed)
        expected = (tuple(_evaluate(a, env, module) for a in found.args),
                    {k: _evaluate(v, env, module) for k, v in found.keywords})
        assert calls == [expected], found.wrapper
        assert clock == [], found.wrapper
        assert (result is sentinel) if found.returns else (result is None), found.wrapper
    return run


def beat_adapter(task, function_key):
    def run(scenario, patch):
        path, name = function_key.split("::")
        module = import_module(path.removesuffix(".py").replace("/", "."))
        assert getattr(module, name).name == task, task
    return run


def is_task_function(path, name):
    function = delegation.top_level_function(delegation.tree_of(path), name)
    return function is not None and delegation.is_task(function)


def derive_family(by_key, taken, direct, static_cases=None, non_temporal=frozenset()):
    """{operation: adapter} for every census row this mechanism credits right now.

    ``taken``: operations already covered elsewhere (static cases, exemptions). ``direct``: the
    persisted-world members, ``{operation: (adapter, transactional)}``-free plain adapters.
    ``static_cases``: the operations with a real proof of their own; only these (and operations this
    function credits) may lend credit. An exempted operation lends credit to a wrapper only when it is
    in ``non_temporal`` (exempt and not a reviewed gap row); a Beat reference never borrows from one.
    """
    proved = set(taken if static_cases is None else static_cases)
    credited = {key: adapter for key, adapter in direct.items() if key in by_key and key not in taken}
    changed = True
    while changed:
        changed = False
        for key in sorted(by_key):
            if key in taken or key in credited:
                continue
            if key.startswith("beat::"):
                function = delegation.beat_function(key.removeprefix("beat::"))
                if function and (function in proved or function in credited):
                    credited[key] = beat_adapter(key.removeprefix("beat::"), function)
                    changed = True
                continue
            path, _, name = key.partition("::")
            if "task" not in path.rsplit("/", 1)[-1] or not is_task_function(path, name):
                continue
            found = delegation.thin_wrapper(key)
            if found and (found.target in proved or found.target in credited or found.target in non_temporal
                          or found.target not in by_key):
                credited[key] = delegation_adapter(found)
                changed = True
    return credited
