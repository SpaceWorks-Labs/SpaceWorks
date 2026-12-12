"""Serializer constructors a handler can reach, given its class/default constants.

Polymorphic request annotations (`EmptyActionSerializer | BroadcastCommandSerializer`)
document every branch; the mounted view's class attributes (`action = "queue"`)
statically exclude some. Only data= constructors in reachable branches count.

Review R1 finding 5: a variant is chosen only when the reachable code is fully
resolved. Every `data=` constructor must resolve to a serializer class (a name,
`module.Serializer`, `self.<attr>` on the MOUNTED class or a statically bound
local), the request/body must reach no other call or read, and exactly one
documented variant may be constructed with no undocumented constructor beside it.
Otherwise None: the operation keeps its input gap instead of an easier variant.
"""
import ast
import inspect
from functools import lru_cache

from rest_framework import serializers

from tests.census.adapters.d07_body import UNKNOWN, value
from tests.census.adapters.d07_source import bind_static_assignments, local_imports, source, static_value

UNRESOLVED = "unresolved"
BODY = frozenset({"data", "body", "POST", "FILES", "stream", "_request", "read"})


def _carrier(node):
    """The request object itself, or its raw body: `request`, `self.request`, `request.data`."""
    if isinstance(node, ast.Name):
        return node.id == "request"
    if isinstance(node, ast.Attribute):
        if node.attr == "request" and isinstance(node.value, ast.Name) and node.value.id == "self":
            return True
        return node.attr in BODY and _carrier(node.value)
    return False


def _serializer(node, namespace, view_cls):
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in {"self", "cls"}:
        found = getattr(view_cls, node.attr, None) if view_cls is not None else None
    else:
        found = static_value(node, namespace)
    if isinstance(found, type) and issubclass(found, serializers.BaseSerializer):
        return found
    return None


@lru_cache(maxsize=None)
def reachable_inputs(handler, view_cls=None):
    """frozenset of constructed serializer classes, or UNRESOLVED."""
    function = inspect.unwrap(handler)
    tree = source(function)
    namespace = {**function.__globals__, **local_imports(function, tree), "self": view_cls, "cls": view_cls}
    bind_static_assignments(tree, namespace)
    found, problems, allowed = set(), [], set()

    class Constructors(ast.NodeVisitor):
        def visit_If(self, node):
            test = value(node.test, {}, view_cls)
            if test is UNKNOWN:
                self.generic_visit(node)
                return
            self.visit(node.test)
            for statement in node.body if test else node.orelse:
                self.visit(statement)

        def visit_Call(self, node):
            data = [item for item in node.keywords if item.arg == "data"]
            if data:
                kind = _serializer(node.func, namespace, view_cls)
                if kind is None:
                    problems.append("constructor " + ast.unparse(node.func))
                else:
                    found.add(kind)
                    allowed.update(id(item) for item in ast.walk(data[0].value))
            for argument in (*node.args, *(item.value for item in node.keywords)):
                if id(argument) not in allowed and _carrier(argument):
                    problems.append("forwards " + ast.unparse(argument) + " to " + ast.unparse(node.func))
            self.generic_visit(node)

        def visit_Attribute(self, node):
            if id(node) not in allowed and node.attr in BODY and _carrier(node):
                problems.append("reads " + ast.unparse(node))
            self.generic_visit(node)

    Constructors().visit(tree)
    return UNRESOLVED if problems else frozenset(found)


def select_variant(variants, handler, view_cls):
    """The single documented variant the mounted handler can construct, else None."""
    reachable = reachable_inputs(handler, view_cls)
    if reachable is UNRESOLVED:
        return None
    documented = {(item if isinstance(item, type) else type(item)): item for item in variants}
    if not reachable or reachable - set(documented):
        return None  # Nothing constructed, or an undocumented constructor is reachable.
    kinds = [documented[kind] for kind in documented if kind in reachable]
    return kinds[0] if len(kinds) == 1 else None
