"""Shared stand-ins for the D04 lot A and lot B shards: rows in memory that answer the real function's own query.

``Rows`` evaluates the filters, ``Q`` objects and ``F`` arithmetic a function hands to the ORM, with SQL's rule that a
comparison with NULL is false. So a moved time limit, or a lost tenant clause, changes which rows come back. An
unknown lookup or attribute raises instead of passing. This file registers no case.
"""
from datetime import timedelta
import operator
from types import SimpleNamespace as NS

from django.db import transaction
from django.db.models import Q
from django.db.models.expressions import CombinedExpression, F, Value
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

STEPS = (-EDGE, timedelta(0), EDGE)
ZERO = timedelta(0)
_OPS = {"exact": operator.eq, "gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le}


def freeze(case, patch):
    patch.setattr(timezone, "now", lambda: case.now)


def no_db(patch):
    """Atomic blocks become no-ops; nothing else about the function changes.

    ``transaction.atomic`` itself is not replaced: a module first imported inside a case would keep the stand-in as its
    decorator for the rest of the run.
    """
    patch.setattr(transaction.Atomic, "__enter__", lambda self: None)
    patch.setattr(transaction.Atomic, "__exit__", lambda self, *args: False)
    patch.setattr(transaction, "on_commit", lambda work, *a, **k: work())


def read(row, path):
    for part in path.split("__"):
        if row is None:
            return None
        if isinstance(row, dict):  # a JSON column
            row = row.get(part)
            continue
        row = getattr(row, "id" if part == "pk" and not hasattr(row, "pk") else part)
    return row


def value(row, expression):
    if isinstance(expression, F):
        return read(row, expression.name)
    if isinstance(expression, Value):
        return expression.value
    if isinstance(expression, CombinedExpression):
        left, right = value(row, expression.lhs), value(row, expression.rhs)
        if left is None or right is None:
            return None
        return {"+": operator.add, "-": operator.sub}[expression.connector](left, right)
    return expression


def _holds(row, lookup, wanted):
    path, _, op = lookup.rpartition("__")
    if op not in (*_OPS, "in", "isnull", "range", "startswith", "contains"):
        path, op = lookup, "exact"
    got = read(row, path or lookup)
    if op == "isnull":
        return (got is None) is wanted
    if op == "in":
        return got in list(wanted)
    if op == "range":
        return got is not None and wanted[0] <= got <= wanted[1]
    if op == "contains":  # a JSON object holds these pairs
        return isinstance(got, dict) and wanted.items() <= got.items()
    if op == "startswith":
        return got is not None and got.startswith(wanted)
    wanted = value(row, wanted)
    if isinstance(got, int) and isinstance(wanted, str) and wanted.isdigit():
        wanted = int(wanted)  # the ORM casts a text key to the column's type
    if op == "exact" and wanted is None:
        return got is None
    return got is not None and wanted is not None and _OPS[op](got, wanted)


def matches(row, condition):
    if isinstance(condition, tuple):
        return _holds(row, *condition)
    results = (matches(row, child) for child in condition.children)
    found = all(results) if condition.connector == Q.AND else any(results)
    return found is not condition.negated


class Values(list):
    def distinct(self):
        return Values(dict.fromkeys(self))

    def first(self):
        return self[0] if self else None

    def exists(self):
        return bool(self)

    def iterator(self, **kwargs):
        return iter(list(self))

    def count(self, *args):
        return len(self) if not args else super().count(*args)

    def order_by(self, *fields):
        return self


class Rows:
    def __init__(self, *rows, store=None):
        self.rows = list(rows)
        self.store = self.rows if store is None else store

    def _like(self, rows):
        return type(self)(*rows, store=self.store)

    def filter(self, *conditions, **lookups):
        wanted = [*conditions, *lookups.items()]
        return self._like([r for r in self.rows if all(matches(r, c) for c in wanted)])

    def exclude(self, *conditions, **lookups):
        dropped = self.filter(*conditions, **lookups).rows
        return self._like([r for r in self.rows if not any(r is d for d in dropped)])

    def all(self, *args, **kwargs):
        return self._like(self.rows)

    select_for_update = select_related = prefetch_related = only = defer = using = all

    def none(self):
        return self._like([])

    def order_by(self, *fields):
        rows = list(self.rows)
        for field in reversed(fields):
            name = field.lstrip("-")
            rows.sort(key=lambda r: (read(r, name) is not None, read(r, name) or 0), reverse=field.startswith("-"))
        return self._like(rows)

    def iterator(self, **kwargs):
        return iter(list(self.rows))

    def __iter__(self):
        return iter(list(self.rows))

    def __len__(self):
        return len(self.rows)

    def __bool__(self):
        return bool(self.rows)

    def __getitem__(self, item):
        return self._like(self.rows[item]) if isinstance(item, slice) else self.rows[item]

    def count(self):
        return len(self.rows)

    def exists(self):
        return bool(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None

    def last(self):
        return self.rows[-1] if self.rows else None

    def get(self, *conditions, **lookups):
        found = self.filter(*conditions, **lookups).rows
        assert len(found) == 1, ("get() on", len(found), lookups)
        return found[0]

    def values_list(self, *names, flat=False):
        if flat:
            return Values(read(r, names[0]) for r in self.rows)
        return Values(tuple(read(r, n) for n in names) for r in self.rows)

    def values(self, *names):
        if len(names) == 1:
            return self.values_list(names[0], flat=True)
        return Values({n: read(r, n) for n in names} for r in self.rows)

    def update(self, **changes):
        for row in self.rows:
            for name, new in changes.items():
                setattr(row, name, value(row, new))
        return len(self.rows)

    def delete(self):
        gone = list(self.rows)
        self.store[:] = [r for r in self.store if not any(r is g for g in gone)]
        return len(gone), {}


def table(patch, model, *rows, kind=Rows):
    found = kind(*rows)
    patch.setattr(model, "objects", found)
    return found


def row(pk, **fields):
    saved = []
    made = NS(pk=pk, id=pk, saved=saved, **fields)
    made.save = lambda **kwargs: saved.append(kwargs.get("update_fields"))
    return made


def case_of(module, name, exercise):
    operation = key(module, name)
    return operation, callable_case(operation, exercise)


# Kept here so a shard can say ``nothing`` for a collaborator whose work is not under test.
def nothing(*args, **kwargs):
    return None
