"""Pure-AST allow-list guards for the ``credited`` Beat shape (decisions 1015, 1027, 1046).

No product code is imported. The old check was a name blacklist (``CLOCK_NAMES``) that missed ``utcnow``, ``local_now``, ``monotonic`` and friends and
never compared the callees of a task with its credited targets. These helpers refuse by allow-list instead:

* ``clock_reads(function)``    every clock-shaped name (names, attributes, import aliases) that appears anywhere in the task body. The credited shape allows NONE; the only
                               exception is the local variable ``today`` of ``credited_today`` tasks, which ``today_source_problem`` then pins to ``_local_candidates``.
* ``unlisted_callees(...)``    every callee of the body that resolves (through its imports, re-exports followed) to a census operation that is not a listed target.
"""
import ast

from tests.census.adapters import d04_delegation as delegation

FORBIDDEN_CLOCKS = frozenset({
    "timezone", "datetime", "date", "time", "now", "utcnow", "today", "localdate", "localtime", "gmtime", "time_ns", "monotonic", "monotonic_ns",
    "perf_counter", "perf_counter_ns", "fromtimestamp", "utcfromtimestamp", "local_now", "as_of", "timedelta", "to_local",
})


def _names(function):
    """(name, node) for every name, attribute, import alias and imported module part in ``function`` (decorators included)."""
    for node in ast.walk(function):
        if isinstance(node, ast.Name):
            yield node.id, node
        elif isinstance(node, ast.Attribute):
            yield node.attr, node
        elif isinstance(node, ast.alias):
            yield node.name.split(".")[-1], node
            if node.asname:
                yield node.asname, node
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield from ((part, node) for part in node.module.split("."))


def clock_reads(function, *, allow=frozenset()):
    """The forbidden clock names present in ``function`` other than the explicitly ``allow``ed local names."""
    return {name for name, node in _names(function)
            if name in FORBIDDEN_CLOCKS and not (name in allow and isinstance(node, ast.Name))}  # an ATTRIBUTE named like an allowed local stays refused


def today_source_problem(function, receivers):
    """None when ``today`` is only the tenant-local date from ``_local_candidates`` handed straight to a per-row callee in ``receivers``; else the reason.

    ``today`` must be stored exactly once, as the second element of a ``for`` tuple target whose iterable is (a call over) a variable assigned from
    ``_local_candidates(...)``; every read must be a plain argument of a call to a listed callee (no arithmetic, comparison, attribute or subscript).
    """
    parents = {child: parent for parent in ast.walk(function) for child in ast.iter_child_nodes(parent)}
    uses = [node for node in ast.walk(function) if isinstance(node, ast.Name) and node.id == "today"]
    stores = [node for node in uses if isinstance(node.ctx, ast.Store)]
    if len(stores) != 1:
        return "today is not stored exactly once"
    loop = parents[parents[stores[0]]]
    target = parents[stores[0]]
    if not (isinstance(loop, ast.For) and loop.target is target and isinstance(target, ast.Tuple) and len(target.elts) == 2 and target.elts[1] is stores[0]):
        return "today is not the second element of a for-loop tuple target"
    sources = {node.id for node in ast.walk(loop.iter) if isinstance(node, ast.Name)}
    assigned = {name.id for node in ast.walk(function) if isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "_local_candidates"
                for name in node.targets if isinstance(name, ast.Name)}
    if not sources & assigned:
        return "the loop does not iterate over the result of _local_candidates"
    for use in uses:
        if use is stores[0]:
            continue
        holder = parents[use]
        holder = parents[holder] if isinstance(holder, ast.keyword) else holder
        callee = holder.func if isinstance(holder, ast.Call) else None
        leaf = callee.id if isinstance(callee, ast.Name) else callee.attr if isinstance(callee, ast.Attribute) else None
        if leaf not in receivers or use is holder.func:
            return f"today is read outside a plain call argument to a listed callee ({leaf})"
    return None


def _function_imports(function, path):
    result = {}
    for node in ast.walk(function):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                result[alias.asname or alias.name] = (delegation.absolute(node, path), alias.name)
    return result


def callee_keys(function_key):
    """{callee leaf name: operation key} for every body call that resolves to a top-level function (re-exports followed)."""
    path, name = function_key.split("::")
    tree = delegation.tree_of(path)
    function = delegation.top_level_function(tree, name)
    imports = {**delegation.imports_of(tree.body, path), **_function_imports(function, path)}
    found = {}
    for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
        func = call.func
        if isinstance(func, ast.Name):
            leaf, home = func.id, None
            if leaf in imports:
                home = delegation.resolve_home(*imports[leaf])
            elif delegation.top_level_function(tree, leaf) is not None:
                home = (path, leaf)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in imports:
            module, original = imports[func.value.id]
            leaf, home = func.attr, delegation.resolve_home(module + "." + original, func.attr)
        else:
            continue
        if home is not None and home != (path, name):
            found[leaf] = home[0] + "::" + home[1]
    return found


def unlisted_callees(function_key, operations, listed):
    """Census-operation callees of the task body that no target covers: {callee name: operation key}. ``listed`` = the target operation keys."""
    return {leaf: key for leaf, key in callee_keys(function_key).items() if key in operations and key not in listed}
