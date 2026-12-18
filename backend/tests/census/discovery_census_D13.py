"""AST switch reads, including aliases, keyword keys and membership wrappers.

Unresolved expressions are obligations, never evidence that an app has no links.
The scanner deliberately keeps ownerless capabilities: each reader has a link.
"""
import ast
from functools import lru_cache
from pathlib import Path

from tests.census.finite_keys_census_D13 import literal as _literal, strings, iteration_bindings, condition_bindings

MODULE_GATES = frozenset({
    "module_enabled", "require_module", "require_module_locked", "require_module_for_servable",
    "module_available",
})
FEATURE_GATES = frozenset({
    "feature_enabled", "require_feature", "require_feature_locked", "configuration_feature_enabled",
    "feature_enabled_servable_ids", "feature_available", "_feature_enabled",
    "capability_on", "require_capability", "require_capability_locked", "require_any_capability",
})
MEMBERSHIP_GATES = frozenset({
    "membership_feature_on", "require_membership_feature", "require_membership_feature_locked",
})


def _assignments(node):
    """Keep positional identity when constants are declared by tuple unpacking."""
    def pairs(target, value):
        if isinstance(target, ast.Name):
            yield target.id, value
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)):
            if len(target.elts) == len(value.elts):
                for left, right in zip(target.elts, value.elts):
                    yield from pairs(left, right)

    if isinstance(node, ast.Assign):
        for target in node.targets:
            yield from pairs(target, node.value)
    elif isinstance(node, ast.AnnAssign):
        yield from pairs(node.target, node.value)


@lru_cache(maxsize=None)
def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _constant(module, name, backend, seen):
    from tests.census.creator_sites_census_D01 import _imports
    if (module, name) in seen:
        return None
    seen = seen | {(module, name)}
    path = backend.joinpath(*module.split(".")).with_suffix(".py")
    if not path.is_file():
        path = backend.joinpath(*module.split("."), "__init__.py")
    if not path.is_file():
        return None
    tree = _tree(path)
    imports = _imports(tree, module, path.name == "__init__.py")
    for node in tree.body:
        for assigned, expression in _assignments(node):
            if assigned != name:
                continue
            if expression is None:
                return None
            # Do not traverse model/registry constructors or arbitrary function
            # calls. Only dictionary projection is interpreted, never executed.
            if any(isinstance(item, ast.Call) and not (
                    isinstance(item.func, ast.Attribute) and item.func.attr in {"items", "keys", "values", "get"}
                    or isinstance(item.func, ast.Name) and item.func.id in {"tuple", "frozenset", "set"})
                   for item in ast.walk(expression)):
                return None
            bindings = {item.id: _constant(module, item.id, backend, seen)
                        for item in ast.walk(expression) if isinstance(item, ast.Name)}
            value = _literal(expression, bindings)
            if value is not None:
                return value
    source, attribute = imports.get(name, (None, None))
    return _constant(source, attribute, backend, seen) if source and attribute else None


@lru_cache(maxsize=None)
def imported_constants(path):
    """Resolve literal imported switch constants without importing any product module."""
    from tests.census.creator_sites_census_D01 import _imports
    backend = Path(__file__).resolve().parents[2]
    module = ".".join(path.relative_to(backend).with_suffix("").parts).removesuffix(".__init__")
    tree = _tree(path)
    imports = _imports(tree, module, path.name == "__init__.py")
    result = {alias: value for alias, (source, name) in imports.items()
              if name and name.isupper() and (value := _constant(source, name, backend, frozenset())) is not None}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.attr.isupper():
            source, name = imports.get(node.value.id, (None, None))
            if source:
                owner = f"{source}.{name}" if name else source
                value = _constant(owner, node.attr, backend, frozenset())
                if value is not None:
                    result[ast.unparse(node)] = value
    return result


def literal_constant(path, name):
    """Resolve one reviewed local registry without importing its models."""
    backend = Path(__file__).resolve().parents[2]
    module = ".".join(path.relative_to(backend).with_suffix("").parts)
    value = _constant(module, name, backend, frozenset())
    assert value is not None, (path, name, "registry is no longer literal; review its consumer")
    return value


def constructor_keys(path, constructor, field, position):
    """Read literal registry rows and dataclass defaults without booting Django."""
    backend = Path(__file__).resolve().parents[2]
    module = ".".join(path.relative_to(backend).with_suffix("").parts)
    tree = _tree(path)
    # Shared constants modules (decision 2001) are followed through their imports; a local
    # literal still wins, and a name that resolves to nothing still fails the assertion below.
    constants = dict(imported_constants(path))
    constants.update({target.id: value for node in tree.body if isinstance(node, ast.Assign)
                      for target in node.targets if isinstance(target, ast.Name)
                      if (value := _constant(module, target.id, backend, frozenset())) is not None})
    definition = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == constructor)
    default = next((node.value for node in definition.body if isinstance(node, ast.AnnAssign)
                    and isinstance(node.target, ast.Name) and node.target.id == field), None)
    keys = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != constructor:
            continue
        value = next((item.value for item in node.keywords if item.arg == field),
                     node.args[position] if len(node.args) > position else default)
        resolved = _literal(value, constants)
        assert isinstance(resolved, tuple), (path, field, ast.unparse(value), "unresolved registry field")
        keys.update(resolved)
    return keys


def reads(source, imported=None, *, module=""):
    """Yield (function, line, kind, key-or-None, expression) for every recognized call."""
    tree = ast.parse(source)
    aliases = {alias.asname or alias.name: alias.name for node in ast.walk(tree)
               if isinstance(node, ast.ImportFrom) for alias in node.names}
    # These prove bucket support, not tenant switches. Match import identity,
    # never a directory exclusion: a real feature read in storage still counts.
    from tests.census.creator_sites_census_D01 import _imports
    imports = _imports(tree, module, False)
    storage_calls = {alias for alias, (owner, name) in imports.items()
                     if owner == "apps.storage_capabilities.runtime" and name == "require_capability"}
    storage_modules = {alias for alias, (owner, name) in imports.items()
                       if (owner, name) in {("apps.storage_capabilities", "runtime"),
                                            ("apps.storage_capabilities.runtime", None)}}
    if module == "apps.storage_capabilities.runtime":
        storage_calls.add("require_capability")
    constants = dict(imported or {})
    for node in tree.body:
        for name, expression in _assignments(node):
            if (value := _literal(expression, constants)) is not None:
                constants[name] = value

    def visit(node, stack, bindings):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            stack = (*stack, node.name)
            bindings = dict(bindings)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                    bindings.pop(argument.arg, None)
                for argument in (node.args.vararg, node.args.kwarg):
                    if argument is not None:
                        bindings.pop(argument.arg, None)
        for name, expression in _assignments(node):
            value = _literal(expression, bindings)
            if value is None:
                bindings.pop(name, None)
            else:
                bindings[name] = value
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            local = dict(bindings)
            for child in node.values:
                yield from visit(child, stack, local)
                local.update(condition_bindings(child, local))
            return
        if isinstance(node, ast.If):
            yield from visit(node.test, stack, dict(bindings))
            positive = {**bindings, **condition_bindings(node.test, bindings)}
            for child in node.body:
                yield from visit(child, stack, positive)
            for child in node.orelse:
                yield from visit(child, stack, dict(bindings))
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                    bindings.pop(child.id, None)
            return
        if isinstance(node, (ast.Try, ast.Match, ast.While)):
            # Never let the last visited arm decide the oracle for a later read.
            # Branch-dependent bindings stay unresolved until explicitly classified.
            for child in ast.iter_child_nodes(node):
                yield from visit(child, stack, dict(bindings))
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                    bindings.pop(child.id, None)
            return
        if isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
            bindings = dict(bindings)
            for generator in node.generators:
                yield from visit(generator.iter, stack, bindings)
                bindings.update(iteration_bindings(generator.target, generator.iter, bindings))
                for condition in generator.ifs:
                    yield from visit(condition, stack, bindings)
            for expression in ([node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]):
                yield from visit(expression, stack, bindings)
            return
        if isinstance(node, ast.For):
            yield from visit(node.iter, stack, bindings)
            local = dict(bindings)
            local.update(iteration_bindings(node.target, node.iter, bindings))
            for statement in node.body:
                yield from visit(statement, stack, local)
            for statement in node.orelse:
                yield from visit(statement, stack, dict(bindings))
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                    bindings.pop(child.id, None)
            return
        if isinstance(node, ast.Call):
            raw = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            name = aliases.get(raw, raw)
            storage_read = (
                isinstance(node.func, ast.Name) and raw in storage_calls
                or isinstance(node.func, ast.Attribute) and raw == "require_capability"
                and isinstance(node.func.value, ast.Name) and node.func.value.id in storage_modules
            )
            if name in MODULE_GATES | FEATURE_GATES | MEMBERSHIP_GATES and not storage_read:
                kind = "module" if name in MODULE_GATES else "feature"
                # module_available takes the key first; tenant-aware helpers take it second.
                index = 0 if name == "module_available" else 1
                argument = node.args[index] if len(node.args) > index else next(
                    (item.value for item in node.keywords
                     if item.arg in {"key", "keys", "module_key", "feature_key"}), None)
                value = _literal(argument, bindings)
                keys = strings(value) or (None,)
                expression = ast.unparse(argument) if argument is not None else "<missing key>"
                if name in MEMBERSHIP_GATES:
                    yield (".".join(stack), node.lineno, "module", "membership", expression)
                for key in keys:
                    if name in MEMBERSHIP_GATES and key:
                        key = "membership." + key
                    yield (".".join(stack), node.lineno, kind, key, expression)
        for child in ast.iter_child_nodes(node):
            yield from visit(child, stack, bindings)

    yield from visit(tree, (), constants)
