"""Resolve literal Django choice values from source, never from product imports.

This only extends the existing equality-CAS primitive. It cannot prove bounds,
affected-row handling, parent admissions or the lifetime of a caller's locks.
Unknown bindings, reassignments, cycles and custom enum behavior fail closed.
"""
import ast

from tests.census.adapters.d03_locks import bindings, imports, source_tree

UNKNOWN = object()
CHOICES = {"django.db.models.TextChoices", "django.db.models.IntegerChoices"}


def names(expr):
    if isinstance(expr, ast.Name):
        return [expr.id]
    if isinstance(expr, ast.Attribute):
        prefix = names(expr.value)
        return [*prefix, expr.attr] if prefix else []
    return []


class ChoiceLiterals:
    def __init__(self, trees=None):
        self.trees = trees or {}

    def tree(self, path):
        return self.trees[path] if path in self.trees else source_tree(path)

    def qualified(self, name, seen):
        if name in seen or len(seen) >= 12:
            return UNKNOWN
        parts = name.split(".")
        for end in range(len(parts) - 1, 0, -1):
            path = "/".join(parts[:end]) + ".py"
            tree = self.tree(path)
            if tree is not None:
                return self.member(path, tree, tree, parts[end:], (*seen, name))
        return UNKNOWN

    def member(self, path, tree, scope, parts, seen):
        if not parts or bindings(scope.body, parts[0]) != 1:
            return UNKNOWN
        name, *tail = parts
        if any(isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
               and names(node)[:1] == [name] for node in ast.walk(scope)):
            return UNKNOWN
        imported = imports(path, tree, tree).get(name) if scope is tree else None
        if imported:
            return self.qualified(".".join([imported, *tail]), seen)
        classes = [node for node in scope.body if isinstance(node, ast.ClassDef) and node.name == name]
        if classes:
            node = classes[0]
            if node.decorator_list or node.keywords:
                return UNKNOWN
            return self.member(path, tree, node, tail, seen)
        assignments = [node for node in scope.body if isinstance(node, ast.Assign)
                       and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                       and node.targets[0].id == name]
        if len(assignments) != 1:
            return UNKNOWN
        value = assignments[0].value
        if scope is tree:
            alias = names(value)
            return self.expression(ast.parse(".".join([*alias, *tail]), mode="eval").body,
                                   path, tree, tree, seen) if alias else UNKNOWN
        # Only a plain Django enum member has a statically known .value.
        if tail or len(scope.bases) != 1:
            return UNKNOWN
        base = names(scope.bases[0])
        imported_base = imports(path, tree, tree).get(base[0]) if base else None
        if not imported_base or ".".join([imported_base, *base[1:]]) not in CHOICES:
            return UNKNOWN
        if bindings(tree.body, base[0]) != 1:
            return UNKNOWN
        if any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for node in scope.body):
            return UNKNOWN
        if isinstance(value, ast.Tuple) and len(value.elts) == 2:
            value = value.elts[0]
        return value.value if isinstance(value, ast.Constant) and type(value.value) in {str, int} else UNKNOWN

    def expression(self, expr, path, tree, owner, seen=()):
        if isinstance(expr, ast.Constant):
            return expr.value if type(expr.value) in {str, int, bool, type(None)} else UNKNOWN
        parts = names(expr)
        if not parts:
            return UNKNOWN
        root = parts[0]
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        enclosing = owner
        while enclosing is not tree:
            if isinstance(enclosing, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [*enclosing.args.posonlyargs, *enclosing.args.args, *enclosing.args.kwonlyargs]
                args += [arg for arg in (enclosing.args.vararg, enclosing.args.kwarg) if arg is not None]
                if root in {arg.arg for arg in args} or bindings(enclosing.body, root):
                    return UNKNOWN
            enclosing = parents.get(enclosing, tree)
        identity = (path, ".".join(parts))
        if identity in seen or len(seen) >= 12:
            return UNKNOWN
        return self.member(path, tree, tree, parts, (*seen, identity))


def literal(site, expr, sources=None):
    root = site.owner
    while root in site.parents:
        root = site.parents[root]
    return (sources or ChoiceLiterals()).expression(expr, site.path, root, site.owner)
