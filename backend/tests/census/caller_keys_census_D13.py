"""Literal callers of reviewed parameterized readers; unknown callers fail closed."""
import ast
from functools import lru_cache
from pathlib import Path

from tests.census.creator_sites_census_D01 import _imports, _target
from tests.census.discovery_census_D13 import _literal, _tree, imported_constants, _assignments
from tests.census.finite_keys_census_D13 import iteration_bindings

BACKEND = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _sources():
    return tuple((path, path.read_text(encoding="utf-8"))
                 for path in sorted((BACKEND / "apps").rglob("*.py"))
                 if "migrations" not in path.parts and "tests" not in path.relative_to(BACKEND / "apps").parts)


def call_keys(source, owner, target, position, keyword, *, default=None, allow_none=False, constants=None):
    tree = ast.parse(source)
    names = _imports(tree, owner, False)
    bindings = dict(constants or {})
    for statement in tree.body:
        for name, value in _assignments(statement):
            bindings[name] = _literal(value, bindings)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found, unknown = set(), []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or _target(call.func, names, owner, ()) != target:
            continue
        supplied = next((item.value for item in call.keywords if item.arg == keyword),
                        call.args[position] if position is not None and len(call.args) > position else None)
        if any(item.arg is None for item in call.keywords) or any(isinstance(arg, ast.Starred) for arg in call.args):
            unknown.append((call.lineno, ast.unparse(call)))
            continue
        local = dict(bindings)
        ancestor = call
        scopes = []
        while ancestor in parents:
            ancestor = parents[ancestor]
            scopes.append(ancestor)
            if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                for argument in (*ancestor.args.posonlyargs, *ancestor.args.args, *ancestor.args.kwonlyargs):
                    local.pop(argument.arg, None)
                for node in ast.walk(ancestor):
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                        local.pop(node.id, None)
        for ancestor in reversed(scopes):
            if isinstance(ancestor, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
                for generator in ancestor.generators:
                    local.update(iteration_bindings(generator.target, generator.iter, local))
            elif isinstance(ancestor, ast.For):
                local.update(iteration_bindings(ancestor.target, ancestor.iter, local))
        value = _literal(supplied, local) if supplied is not None else default
        if allow_none and (supplied is None and default is None
                           or isinstance(supplied, ast.Constant) and supplied.value is None):
            continue
        values = value if isinstance(value, tuple) else (value,)
        if not all(isinstance(key, str) for key in values):
            unknown.append((call.lineno, ast.unparse(call)))
        else:
            found.update(values)
    return frozenset(found), tuple(unknown)


@lru_cache(maxsize=None)
def literal_callers(module, function, position, keyword, *, allow_none=False, forwarding=()):
    definition = next(node for node in _tree(BACKEND.joinpath(*module.split('.')).with_suffix('.py')).body
                      if isinstance(node, ast.FunctionDef) and node.name == function)
    if position is None:
        assert keyword in {arg.arg for arg in definition.args.kwonlyargs}, (module, function, "signature drift")
    else:
        assert definition.args.args[position].arg == keyword, (module, function, "signature drift")
    defaults = dict(zip([arg.arg for arg in definition.args.args[-len(definition.args.defaults):]],
                        definition.args.defaults)) if definition.args.defaults else {}
    defaults.update((arg.arg, value) for arg, value in zip(definition.args.kwonlyargs, definition.args.kw_defaults))
    constants = dict(imported_constants(BACKEND.joinpath(*module.split('.')).with_suffix('.py')))
    for node in _tree(BACKEND.joinpath(*module.split('.')).with_suffix('.py')).body:
        for name, value in _assignments(node):
            constants[name] = _literal(value, constants)
    default = _literal(defaults.get(keyword), constants)
    keys, unresolved = set(), []
    for path, source in _sources():
        if function not in source:
            continue
        owner = ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        found, unknown = call_keys(source, owner, (module, function), position, keyword,
                                  default=default, allow_none=allow_none, constants=imported_constants(path))
        keys.update(found)
        where = path.relative_to(BACKEND).as_posix()
        # `forwarding` names a wrapper's own pass-through call; the caller resolves the wrapper's callers too.
        unresolved.extend((where, *row) for row in unknown if (where, row[1]) not in forwarding)
    # Returning None preserves the caller's unresolved obligation. A known subset
    # cannot certify independence while any call can pass an unknown key.
    return None if unresolved else keys
