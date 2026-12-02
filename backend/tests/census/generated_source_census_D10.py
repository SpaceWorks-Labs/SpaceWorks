"""AST-only writer families. Every recorded site must have a source certificate.

Ambiguous receivers, imports and nested scopes remain named gaps. Discovery's
candidate set is unchanged; negative certificates explain concrete false positives.
"""
import ast
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from importlib.util import resolve_name

from tests.census.discovery_census_D10 import (
    _Writers, declared_state_fields, module_name, source_trees, state_writers,
)


class SourceGap(AssertionError):
    """A missing fact; never an exemption or a product-defect xfail."""


@dataclass(frozen=True)
class Definition:
    module: str
    path: object
    node: object
    parents: tuple
    sites: tuple

    @property
    def location(self):
        return f"{self.path.as_posix()}:{self.node.lineno}"


class RecordedWriters(_Writers):
    def __init__(self, path, models):
        super().__init__(path, models)
        self.sites = {}

    def record(self, node, names):
        super().record(node, names)
        if self.scope and names:
            key = f"{module_name(self.path)}.{'.'.join(self.scope)}"
            self.sites.setdefault(key, {})[id(node)] = node


@lru_cache(maxsize=1)
def definitions():
    models, result = {}, {}
    for field in declared_state_fields():
        models.setdefault(field.key.split(".")[-2], set()).add(field.key.split(".")[-1])
    for path, tree in source_trees():
        aliases = dict(models)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                aliases.update({name.asname: models[name.name] for name in node.names
                                if name.asname and name.name in models})
        visitor = RecordedWriters(path, aliases)
        visitor.visit(tree)

        def walk(node, names=(), parents=()):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names = (*names, node.name)
                key = module_name(path) + "." + ".".join(names)
                if key in visitor.sites:
                    result[key] = Definition(module_name(path), path, node, parents,
                                             tuple(visitor.sites[key].values()))
                parents = (*parents, node)
            for child in ast.iter_child_nodes(node):
                walk(child, names, parents)

        walk(tree)
    assert set(result) == {writer.key for writer in state_writers()}
    return result


def imports(definition, *, class_bases=False):
    """Only lexical imports; conflicting or branch-local imports are unresolved."""
    tree = next(tree for path, tree in source_trees() if path == definition.path)
    scopes = [tree, *(parent for parent in definition.parents if isinstance(parent, ast.FunctionDef))]
    if not class_bases:
        scopes.append(definition.node)
    result = {}
    for scope in scopes:
        for node in scope.body:
            if isinstance(node, ast.ImportFrom):
                package = definition.module.rsplit(".", 1)[0]
                owner = resolve_name("." * node.level + (node.module or ""), package) if node.level else node.module
                for name in node.names:
                    if name.name != "*":
                        result[name.asname or name.name] = f"{owner}.{name.name}"
            elif isinstance(node, ast.Import):
                for name in node.names:
                    result[name.asname or name.name.split(".")[0]] = name.name if name.asname else name.name.split(".")[0]
        # Imports with reassigned/parameter-shadowed names have no static binding.
        rebound = set()
        def stores(node):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                rebound.add(node.name)
                return
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                rebound.add(node.id)
            for child in ast.iter_child_nodes(node):
                stores(child)
        for statement in scope.body:
            stores(statement)
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            rebound.update(arg.arg for arg in [*scope.args.posonlyargs, *scope.args.args, *scope.args.kwonlyargs])
        for name in rebound:
            result[name] = "<unresolved>"
    return result


def qualified(node, bindings):
    if isinstance(node, ast.Name):
        return bindings.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return qualified(node.value, bindings) + "." + node.attr
    return "<computed>"


def exception_class(cls, bindings):
    # Every base must be an established exception type. Unknown mixins cannot
    # silently turn self.status into an inert scalar.
    bases = {qualified(base, bindings) for base in cls.bases}
    return (not cls.decorator_list and not cls.keywords and not any(
        isinstance(node, ast.FunctionDef) and node.name in {"__setattr__", "__new__"} for node in cls.body)
        and bool(bases) and bases <= {
        "Exception", "RuntimeError", "ValueError", "AssertionError",
        "rest_framework.exceptions.APIException",
    })


def negative_reason(definition):
    bindings = imports(definition)
    sites = definition.sites
    owner = definition.parents[-1] if definition.parents else None
    self_bound = (isinstance(definition.node, ast.FunctionDef) and not definition.node.decorator_list
                  and definition.node.args.args and definition.node.args.args[0].arg == "self"
                  and not any(isinstance(node, ast.Name) and node.id == "self"
                              and isinstance(node.ctx, (ast.Store, ast.Del)) for node in ast.walk(definition.node)))
    descriptors = isinstance(owner, ast.ClassDef) and any(
        isinstance(node, ast.FunctionDef) and node.name in {"status", "state"}
        or isinstance(node, (ast.Assign, ast.AnnAssign)) and any(
            isinstance(target, ast.Name) and target.id in {"status", "state"}
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target])) for node in owner.body)
    if (definition.node.name == "__init__" and isinstance(owner, ast.ClassDef)
            and self_bound and not descriptors and exception_class(owner, imports(definition, class_bases=True)) and all(
                isinstance(site, ast.Attribute) and isinstance(site.ctx, ast.Store)
                and isinstance(site.value, ast.Name) and site.value.id == "self" for site in sites)):
        return (f"{definition.location}: {owner.name} directly inherits only exception types; "
                "all discovered state stores belong to the exception instance, not a model row.")
    if all(isinstance(site, ast.Call) and qualified(site.func, bindings) == "icalendar.Event" for site in sites):
        return (f"{definition.location}: every candidate site constructs the explicitly imported "
                "icalendar.Event value object; it is not apps.events' persistent Event model.")
    raise SourceGap(f"{definition.location}: exact persistent receiver, initial-state constructor, "
                    "allowed/refused command policy and complete row/audit/replay projection required")


def writer_reasons(excluded=()):
    reasons, gaps = {}, {}
    found = definitions()
    sizes = Counter(key.split(".")[1] for key in found if key not in excluded)
    for key in sorted(found, key=lambda item: (-sizes[item.split(".")[1]], item)):
        definition = found[key]
        if key in excluded:
            continue
        try:
            reasons[key] = negative_reason(definition)
        except SourceGap as error:
            gaps[key] = str(error)
    assert set(reasons).isdisjoint(gaps)
    assert set(reasons) | set(gaps) == set(definitions()) - set(excluded)
    return reasons, gaps


def table_shape(node):
    """Recognize a complete two-statement guard/assignment helper, not a call hint."""
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body.pop(0)
    if not isinstance(node, ast.FunctionDef) or node.decorator_list or len(body) != 2 or not isinstance(body[0], ast.If):
        raise SourceGap("complete undecorated two-statement table guard required")
    guard, write = body
    if (guard.orelse or len(guard.body) != 1 or not isinstance(guard.body[0], ast.Raise)
            or guard.body[0].cause is not None or not isinstance(guard.body[0].exc, ast.Call) or guard.body[0].exc.args
            or guard.body[0].exc.keywords or not isinstance(guard.test, ast.Compare)
            or len(guard.test.ops) != 1 or not isinstance(guard.test.ops[0], ast.NotIn)
            or not isinstance(write, ast.Assign) or len(write.targets) != 1):
        raise SourceGap("one unconditional assignment and one argument-free typed refusal required")
    incoming = guard.test.left
    if not isinstance(incoming, ast.Tuple) or len(incoming.elts) != 2:
        raise SourceGap("guard must test exactly (row.state, destination)")
    source, target = incoming.elts
    if (not isinstance(source, ast.Attribute) or source.attr not in {"status", "state"}
            or not isinstance(source.value, ast.Name) or not isinstance(target, ast.Name)
            or ast.dump(write.targets[0], include_attributes=False).replace("Store()", "Load()")
            != ast.dump(source, include_attributes=False)
            or ast.dump(write.value) != ast.dump(target)):
        raise SourceGap("guard-to-assignment receiver/field/destination binding required")
    args = node.args
    if ([item.arg for item in args.args] != [source.value.id, target.id] or args.posonlyargs
            or args.kwonlyargs or args.defaults or args.vararg or args.kwarg):
        raise SourceGap("exact row/destination signature required")
    return source.attr, guard.test.comparators[0], guard.body[0].exc.func
