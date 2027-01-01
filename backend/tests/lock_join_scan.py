"""Finds the row locks PostgreSQL refuses.

It refuses ``FOR UPDATE`` on the nullable side of an outer join and on DISTINCT, GROUP BY or UNION rows.
Each queryset with ``select_for_update`` in ``apps`` is rebuilt from its source, through local names and small helper
functions, and compiled with the PostgreSQL compiler. No database is needed. A value the scan cannot know becomes a
column of the row, so only the joins and clauses count.
"""

import ast
import builtins
import importlib
import inspect
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import EmptyResultSet, FieldError
from django.db import connection
from django.db.models import F, Manager, Q, QuerySet

ROOT = Path(__file__).resolve().parents[1]
FILTERS = {"filter", "exclude", "get"}
NAMES = {"select_related", "order_by", "distinct", "values", "values_list", "only", "defer"}
SAME = {"all", "iterator", "using", "prefetch_related"}
ENDS = {"first", "last", "get", "get_or_create", "update_or_create", "exists", "count", "update", "delete"}
UNSUPPORTED = (FieldError, TypeError, ValueError, AttributeError, NotImplementedError)


def _outer_text(sql):
    """The statement without anything in brackets: a subquery has its own rules."""
    depth, kept = 0, []
    for char in sql:
        depth -= char == ")"
        if depth == 0:
            kept.append(char)
        depth += char == "("
    return "".join(kept)


def refusal(rows, *, keep_default_order):
    """Why PostgreSQL would refuse this locked queryset, "" when it would not, None when it cannot be compiled."""
    query = rows.query.clone()
    if not keep_default_order and not query.order_by:
        query.clear_ordering(force=True)
    try:
        sql = _outer_text(query.get_compiler(connection=connection).as_sql()[0])
    except (EmptyResultSet, *UNSUPPORTED):
        return None  # e.g. ``of`` names a relation that a later select_related adds
    if query.combinator or query.distinct or " GROUP BY " in sql:
        return "DISTINCT, GROUP BY or UNION rows cannot be locked"
    targets = set(re.findall(r'"([^"]+)"', sql.rpartition(" UPDATE")[2]))
    for join in re.finditer(r'LEFT OUTER JOIN "([^"]+)"(?: ("?[\w]+"?))? ON', sql):
        alias = (join[2] or join[1]).strip('"')
        if not targets or alias in targets:
            return f"the lock covers the nullable side of the join to {join[1]}"
    return ""


class Scan:
    """Evaluates the querysets of one function; anything else is None."""

    def __init__(self, names, path, report, depth=0):
        self.names, self.path, self.report, self.depth = names, path, report, depth
        self.local, self.returned = {}, None

    def value(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self.local[node.id] if node.id in self.local else self.names.get(node.id, getattr(builtins, node.id, None))
        if isinstance(node, (ast.Tuple, ast.List)):
            return tuple(self.value(item) for item in node.elts)
        if isinstance(node, ast.IfExp):
            chosen, other = self.value(node.body), self.value(node.orelse)
            return chosen if isinstance(chosen, (QuerySet, Manager, tuple)) else other
        if isinstance(node, ast.Dict):  # lookups spread later with ``**``: names known, values read there
            return {name: item for key, item in zip(node.keys, node.values)
                    if key is not None and isinstance(name := self.value(key), str)}
        if isinstance(node, ast.JoinedStr):
            parts = [self.value(part.value if isinstance(part, ast.FormattedValue) else part) for part in node.values]
            return "".join(parts) if all(isinstance(part, str) for part in parts) else None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.value(node.left), self.value(node.right)
            return left + right if isinstance(left, str) and isinstance(right, str) else None
        if isinstance(node, ast.Attribute):
            owner = self.value(node.value)
            return getattr(owner, node.attr, None) if inspect.isclass(owner) or inspect.ismodule(owner) else None
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitOr, ast.BitAnd)):
            left, right = self.value(node.left), self.value(node.right)
            if isinstance(left, Q) and isinstance(right, Q) or isinstance(left, QuerySet) and isinstance(right, QuerySet):
                return left | right if isinstance(node.op, ast.BitOr) else left & right
            return left if left is not None else right
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert) and isinstance(self.value(node.operand), Q):
            return ~self.value(node.operand)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            return self.value(node.value)
        return self.call(node) if isinstance(node, ast.Call) else None

    def lookups(self, call):
        """(name, value node) of each keyword, also of those spread from a dict."""
        for keyword in call.keywords:
            if keyword.arg is not None:
                yield keyword.arg, keyword.value
                continue
            spread = self.value(keyword.value)
            for name, item in spread.items() if isinstance(spread, dict) else ():
                if isinstance(name, str):
                    yield name, item if isinstance(item, ast.AST) else ast.Constant(item)

    def conditions(self, call):
        for name, node in self.lookups(call):
            if name in ("defaults", "create_defaults"):
                continue
            given = self.value(node)
            path, _, lookup = name.rpartition("__")
            if lookup == "in":
                yield (name, given) if isinstance(given, QuerySet) else (path, F("pk"))
            elif lookup == "range":
                yield name, (F("pk"), F("pk"))
            elif isinstance(given, bool) or lookup == "isnull":
                yield name, given if isinstance(given, bool) else True
            else:
                null = isinstance(node, ast.Constant) and node.value is None
                yield name, None if null else F("pk")

    def call(self, node):
        if isinstance(node.func, ast.Attribute):
            rows = self.value(node.func.value)
            if isinstance(rows, (QuerySet, Manager)):
                return self.step(rows.all(), node.func.attr, node)
        target = self.value(node.func)
        if target is Q:
            return Q(*[item for item in map(self.value, node.args) if isinstance(item, Q)], **dict(self.conditions(node)))
        if target is get_user_model:
            return get_user_model()
        if inspect.isclass(target) and target.__module__.startswith("django.db.models"):
            try:
                return target(*[F("pk") if item is None else item for item in map(self.value, node.args)])
            except UNSUPPORTED:
                return None
        if followed(target) and self.depth < 3:
            return self.helper(inspect.unwrap(target), node)
        return None

    def helper(self, function, node):
        tree = function_node(function)
        if tree is None:
            return None
        names = [argument.arg for argument in (*tree.args.args, *tree.args.kwonlyargs)]
        given = dict.fromkeys(names) | dict(zip(names, map(self.value, node.args)))
        given |= {item.arg: self.value(item.value) for item in node.keywords if item.arg in given}
        seen = function, *(id(item) if isinstance(item, (QuerySet, Q)) else repr(item) for item in given.values())
        if seen not in self.report.helpers:
            self.report.helpers[seen] = None, given  # a helper that calls itself stops here
            inner = Scan(function.__globals__, module_path(function), self.report, self.depth + 1)
            inner.local = dict(given)
            inner.body(tree.body)
            self.report.helpers[seen] = inner.returned, given  # keeps the arguments, so their ids stay unique
        return self.report.helpers[seen][0]

    def step(self, rows, name, node):
        texts = [item for item in map(self.value, node.args) if item is not None]
        try:
            if name in FILTERS:
                for item in texts:
                    if isinstance(item, Q):
                        rows = getattr(rows, "exclude" if name == "exclude" else "filter")(item)
                for path, given in self.conditions(node):
                    rows = getattr(rows, "exclude" if name == "exclude" else "filter")(**{path: given})
            elif name in ("annotate", "alias"):
                rows = getattr(rows, name)(**{item.arg: self.value(item.value) or F("pk") for item in node.keywords if item.arg})
            elif name in NAMES:
                rows = getattr(rows, name)(*texts)
            elif name == "select_for_update":
                targets = next((self.value(item.value) for item in node.keywords if item.arg == "of"), None) or ()
                rows = rows.select_for_update(of=targets)
            elif name == "union":
                rows = rows.union(*[item for item in texts if isinstance(item, QuerySet)])
            elif name not in SAME and name not in ENDS:
                method = getattr(type(rows), name, None)
                return self.helper(method, ast.Call(node.func, [node.func.value, *node.args], node.keywords)) if (
                    followed(method) and self.depth < 3) else None
        except UNSUPPORTED:
            return rows  # a value the scan had to guess does not fit this field; the joins so far still count
        self.report.check(rows, self.path, node.lineno, keep_default_order=name in ("first", "last"))
        return None if name in ENDS else rows

    def body(self, statements):
        for statement in statements:
            self.statement(statement)

    def statement(self, node):
        if isinstance(node, ast.ImportFrom):
            self.imported(node)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            self.local[node.targets[0].id] = self.value(node.value)
            if not isinstance(node.value, ast.Call):
                self.inside(node.value)
        elif isinstance(node, ast.Return) and node.value is not None:
            self.returned = self.value(node.value) if self.returned is None else self.returned
            self.inside(node.value)
        elif isinstance(node, ast.If):
            self.inside(node.test)
            before, self.local = self.local, dict(self.local)
            self.body(node.orelse)
            otherwise, self.local = self.local, dict(before)
            self.body(node.body)
            if isinstance(node.body[-1], (ast.Return, ast.Raise, ast.Continue)):
                self.local = otherwise
            elif not isinstance(node.orelse[-1] if node.orelse else None, (ast.Return, ast.Raise, ast.Continue)):
                self.local |= {name: rows for name, rows in otherwise.items()
                               if isinstance(rows, QuerySet) and rows.query.select_for_update}
        elif isinstance(node, ast.For):
            rows = self.value(node.iter)
            if isinstance(rows, QuerySet):
                self.report.check(rows, self.path, node.lineno, keep_default_order=True)
            self.inside(node.iter)
            self.body([*node.body, *node.orelse])
        else:
            for child in ast.iter_child_nodes(node) if not isinstance(node, (ast.FunctionDef, ast.ClassDef)) else ():
                if isinstance(child, ast.stmt):
                    self.statement(child)
                elif isinstance(child, ast.ExceptHandler):
                    self.body(child.body)
                else:
                    self.inside(child)

    def inside(self, node):
        """Evaluate every call chain in an expression, from its outermost call."""
        if isinstance(node, ast.Call):
            self.value(node)
        for child in ast.iter_child_nodes(node):
            if not (isinstance(node, ast.Call) and child is node.func):
                self.inside(child)

    def imported(self, node):
        package = self.names.get("__package__")
        try:
            module = importlib.import_module("." * node.level + (node.module or ""), package)
        except ImportError:
            return
        self.local.update({item.asname or item.name: getattr(module, item.name, None) for item in node.names})


class Report:
    def __init__(self):
        self.reached, self.faults, self.helpers = set(), {}, {}

    def check(self, rows, path, line, *, keep_default_order):
        reason = refusal(rows, keep_default_order=keep_default_order) if rows.query.select_for_update else None
        if reason is not None:
            self.reached.add((path, line))
        if reason:
            self.faults[path, line] = reason


TREES = {}


def followed(function):
    return inspect.isfunction(function) and function.__module__.startswith(("apps.", "tests."))


def module_path(function):
    return Path(function.__code__.co_filename).relative_to(ROOT).as_posix()


def function_node(function):
    source = Path(function.__code__.co_filename)
    if source not in TREES:
        TREES[source] = {}
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.FunctionDef):
                TREES[source][min([node.lineno, *[item.lineno for item in node.decorator_list]])] = node
    return TREES[source].get(function.__code__.co_firstlineno)


def scan(tree, names, path, report):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            Scan(names, path, report).body(node.body)
