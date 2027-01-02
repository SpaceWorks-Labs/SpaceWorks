"""Literal-argument closures of the dynamic gate readers (split out of dynamic_keys_census_D13).

Every key comes from product source; a non-literal value answers None, which re-opens the reader as unresolved.
"""
import ast
import re

from tests.census.caller_keys_census_D13 import _sources
from tests.census.creator_sites_census_D01 import _imports, _target
from tests.census.reader_keys_census_D13 import BACKEND


def call_pattern(function):
    return r'\b' + re.escape(function) + r'\('


def _vararg_forward(module, function, start, seen=()):
    """Literal modules passed to `function(..., *modules)` from `start`, following `*param` forwards."""
    keys = set()
    for path, source in _sources():
        if not re.search(call_pattern(function), source):
            continue
        owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        tree = ast.parse(source)
        names = _imports(tree, owner, False)
        parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or _target(call.func, names, owner, ()) != (module, function):
                continue
            for index, argument in enumerate(call.args[start:], start):
                if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    keys.add(argument.value)
                elif isinstance(argument, ast.Starred) and isinstance(argument.value, ast.Name):
                    top = call
                    while top in parents and not (isinstance(top, ast.FunctionDef) and isinstance(parents.get(top), ast.Module)):
                        top = parents[top]
                    params = [a.arg for a in top.args.args] if isinstance(top, ast.FunctionDef) else []
                    name = argument.value.id
                    if name in params and (owner, top.name, name) not in seen:
                        inner = _positional_forward(owner, top.name, params.index(name), seen + ((owner, top.name, name),))
                        if inner is None:
                            return None
                        keys |= inner
                    elif name not in params:
                        return None
                else:
                    return None
            if call.keywords:
                return None
    return keys


def _positional_forward(module, function, position, seen):
    """Literal tuples/lists passed at `position` of `function`."""
    keys = set()
    for path, source in _sources():
        if not re.search(call_pattern(function), source):
            continue
        owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        tree = ast.parse(source)
        names = _imports(tree, owner, False)
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or _target(call.func, names, owner, ()) != (module, function):
                continue
            if len(call.args) <= position or not isinstance(call.args[position], (ast.Tuple, ast.List)):
                return None
            for item in call.args[position].elts:
                if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
                    return None
                keys.add(item.value)
    return keys


def contribution_features():
    """Every capability the contributions package can pass as `feature`: keyword values, assignments and
    the `_feature` helper's returns. Any value built from anything but literals, names and ternaries refuses."""
    allowed = (ast.Constant, ast.Name, ast.Attribute, ast.IfExp, ast.Compare, ast.Dict, ast.Load, ast.Eq, ast.Call,
               ast.Subscript, ast.BoolOp, ast.And, ast.Or, ast.keyword)
    keys = set()
    for path, source in _sources():
        if 'apps/events/contributions/' not in path.relative_to(BACKEND).as_posix():
            continue
        tree = ast.parse(source)
        values = []
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == 'feature':
                values.append(node.value)
            elif isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'feature' for t in node.targets):
                values.append(node.value)
            elif isinstance(node, ast.FunctionDef) and node.name == '_feature':
                values.extend(r.value for r in ast.walk(node) if isinstance(r, ast.Return) and r.value)
        for value in values:
            for item in ast.walk(value):
                if not isinstance(item, allowed):
                    return None
                if isinstance(item, ast.Call) and ((getattr(item.func, 'id', None) or getattr(item.func, 'attr', None)) not in {'_feature', 'get'}):
                    return None
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    keys.add(item.value)
    from apps.makerspaces.capability_definitions import FEATURES
    return {key for key in keys if key in FEATURES} if keys else None
