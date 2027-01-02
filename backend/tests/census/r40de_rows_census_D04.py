"""In-memory rows for lots D and E: a stand-in manager that really evaluates the lookups the app passes it, so a
limit inside a query is judged at one microsecond before, at and after without a database. Unknown lookups refuse."""
from contextlib import nullcontext
from types import SimpleNamespace as NS

from django.db.models import F, Q

_OPS = {
    "exact": lambda value, want: value == want,
    "lt": lambda value, want: value is not None and value < want,
    "lte": lambda value, want: value is not None and value <= want,
    "gt": lambda value, want: value is not None and value > want,
    "gte": lambda value, want: value is not None and value >= want,
    "in": lambda value, want: value in list(want),
    "isnull": lambda value, want: (value is None) is want,
    "startswith": lambda value, want: str(value).startswith(want),
    "contains": lambda value, want: all(item in value for item in want),
}
ATOMIC = NS(atomic=lambda *a, **k: nullcontext(), on_commit=lambda call, **k: call())


def _read(row, path):
    for name in path:
        if row is None:
            return None
        row = getattr(row, "pk" if name == "id" and not hasattr(row, "id") else name)
    return row


def _holds(row, name, want):
    path = name.split("__")
    op = path.pop() if len(path) > 1 and path[-1] in _OPS else "exact"
    value = _read(row, path)
    if isinstance(want, F):
        want = _read(row, want.name.split("__"))
        if want is None:
            return False
    if op == "exact" and hasattr(value, "pk") and not hasattr(want, "pk"):
        value = value.pk
    return _OPS[op](value, want)


def _matches(row, node):
    if isinstance(node, Q):
        results = [_matches(row, child) for child in node.children]
        found = any(results) if node.connector == Q.OR else all(results)
        return not found if node.negated else found
    return _holds(row, *node)


class Rows:
    def __init__(self, rows):
        self.rows = list(rows)

    def filter(self, *nodes, **lookups):
        wanted = [*nodes, *lookups.items()]
        return Rows(row for row in self.rows if all(_matches(row, node) for node in wanted))

    def exclude(self, *nodes, **lookups):
        dropped = self.filter(*nodes, **lookups).rows
        return Rows(row for row in self.rows if row not in dropped)

    def _same(self, *args, **kwargs):
        return Rows(self.rows)

    all = select_related = prefetch_related = select_for_update = distinct = annotate = only = defer = _same

    def order_by(self, *names):
        rows = list(self.rows)
        for name in reversed(names):
            rows.sort(key=lambda row, n=name.lstrip("-"): _read(row, n.split("__")), reverse=name.startswith("-"))
        return Rows(rows)

    def values_list(self, *names, flat=False):
        if flat:
            return Rows(_read(row, names[0].split("__")) for row in self.rows)
        return Rows(tuple(_read(row, name.split("__")) for name in names) for row in self.rows)

    def values(self, *names):
        return Rows(_read(row, names[0].split("__")) for row in self.rows) if len(names) == 1 else Rows(self.rows)

    def delete(self):
        for row in self.rows:
            row.deleted = True
        return len(self.rows), {}

    def first(self):
        return self.rows[0] if self.rows else None

    def get(self, *nodes, **lookups):
        found = self.filter(*nodes, **lookups).rows
        assert len(found) == 1, ("stand-in get", nodes, lookups, len(found))
        return found[0]

    def exists(self):
        return bool(self.rows)

    def count(self):
        return len(self.rows)

    def update(self, **values):
        for row in self.rows:
            for name, value in values.items():
                setattr(row, name, value)
        return len(self.rows)

    def __iter__(self):
        return iter(self.rows)

    def iterator(self, **kwargs):
        return iter(self.rows)

    def __len__(self):
        return len(self.rows)

    def __bool__(self):
        return bool(self.rows)

    def __getitem__(self, item):
        return Rows(self.rows[item]) if isinstance(item, slice) else self.rows[item]


def no_transactions(patch):
    """For a function decorated with ``transaction.atomic``: its rows are stand-ins, so nothing opens."""
    from django.db import transaction
    patch.setattr(transaction.Atomic, "__enter__", lambda self: None)
    patch.setattr(transaction.Atomic, "__exit__", lambda self, *exc: False)
