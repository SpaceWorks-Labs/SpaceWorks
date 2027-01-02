"""The order in which a purge would lock rows, read from the code that deletes them. It needs no rows.

The real purge runs on an empty space. Each ``.delete()`` is expanded by Django's own collector as if every related
table held a row, so a cascade or a cleared link counts where Django would take it. Locking queries, updates and raw
deletes count where they run. A lock that names a kind, a channel or a state is compared with the delete or update it
was taken for: a narrower lock is a fault. What the recorder does not see: a write behind ``if rows:`` or inside a loop
over rows, rows of other spaces, a lock narrowed by any other condition, ``Model.save()``, raw ``UPDATE`` and
``SELECT ... FOR``, advisory locks, and the KEY SHARE an insert takes on its parents.
"""
import re
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection
from django.db.models import PROTECT, RESTRICT, Model, QuerySet
from django.db.models.deletion import Collector
from django.db.models.lookups import Exact, In
from django.db.models.sql.compiler import SQLCompiler

from apps.core.lock_order import LOCK_SUCCESSORS, PK_ORDERED_TABLES, ROW_LOCK_LEVELS

LEVELS = {table: level for level, tables in ROW_LOCK_LEVELS.items() for table in tables}
RAW_DELETE = re.compile(r"\s*DELETE\s+FROM\s+(\w+)", re.IGNORECASE)
SESSION = re.compile(r"\s*(?:SET\s|SELECT\s+(?P<call>pg_\w+|set_config|current_setting)\(\s*(?:'(?P<name>[\w.]+)')?"
                     r"(?:\s*,\s*'(?P<value>[^']*)')?)", re.IGNORECASE)


class _Rows(list):
    """One row of a model, in the shape in which the collector reads a queryset."""

    query = SimpleNamespace(select_related=False)

    def __init__(self, model, empty=False):
        super().__init__([] if empty else [model(pk=-1)])
        self.model = model

    def only(self, *_fields):
        return self

    def _raw_delete(self, using):
        raise AssertionError("Only the order is read.")


class _FullCollector(Collector):
    def related_objects(self, related_model, related_fields, objs):
        # A protected row refuses the delete, so the purge has removed it before.
        refuses = any(field.remote_field.on_delete in (PROTECT, RESTRICT) for field in related_fields)
        return _Rows(related_model, empty=refuses)


def delete_order(model):
    """The tables Django locks when it deletes one row of ``model`` that has every kind of related row."""
    collector = _FullCollector(using="default")
    collector.collect(_Rows(model))
    collector.sort()
    return [*(rows.model._meta.db_table for rows in collector.fast_deletes),
            *(field.model._meta.db_table for field, _value in collector.field_updates),
            *(model._meta.db_table for model in collector.data)]


def _locked_tables(query):
    own = query.model._meta.db_table
    if query.select_for_update_of:
        return [own]  # every purge lock names `self`
    return [own, *(join.table_name for alias, join in query.alias_map.items()
                   if query.alias_refcount[alias] and join.table_name != own)]


def _kinds(query):
    """{column: values} for the conditions on a column of fixed choices, or a ``source_kind``, that every row meets."""
    found = {}
    for lookup in () if query.where.connector != "AND" or query.where.negated else query.where.children:
        column = getattr(getattr(lookup, "lhs", None), "target", None)
        if isinstance(lookup, (Exact, In)) and column is not None and column.model is query.model and (
                column.choices or column.name == "source_kind"):
            values = lookup.rhs if isinstance(lookup, In) else [lookup.rhs]
            if isinstance(values, (list, tuple, set, frozenset)):
                found[column.name] = set(values)
    return found


def _not_locked(model, wanted, locks):
    """The kinds of ``model`` that ``wanted`` covers and no lock of ``locks`` does: {column: values}."""
    missing = {}
    for name in {name for lock in locks for name in lock}:
        if all(name in lock for lock in locks):
            every = {value for value, _label in model._meta.get_field(name).flatchoices} or {"any other"}
            if left := wanted.get(name, every) - set().union(*(lock[name] for lock in locks)):
                missing[name] = left
    return missing


class Recorder:
    def __init__(self):
        self.transactions = []

    def take(self, source, tables, query=None):
        if not connection.in_atomic_block:
            return
        outer = connection.atomic_blocks[0]
        if not self.transactions or self.transactions[-1][0] is not outer:
            self.transactions.append((outer, []))
        own = (query.model, _kinds(query)) if query is not None else (None, {})
        self.transactions[-1][1].extend(
            (table, source, *(own if own[0] and table == own[0]._meta.db_table else (None, {})))
            for table in tables if table in LEVELS)

    def tables(self):
        return {table for _outer, trace in self.transactions for table, *_rest in trace}

    def faults(self):
        """Every table whose first lock comes after a later level, or takes rows that need PK order without one."""
        found = []
        for _outer, trace in self.transactions:
            held, highest, in_time = set(), (0, ""), {}
            for table, source, model, kinds in trace:
                level = LEVELS[table]
                if level >= highest[0] and source.startswith("lock "):
                    in_time.setdefault(table, []).append(kinds)
                if table in held:
                    if model and level < highest[0] and not source.startswith("lock "):
                        for name, left in _not_locked(model, kinds, in_time.get(table, [])).items():
                            found.append(f"{table} was locked in time without {name} {sorted(left)}: {source}")
                    continue
                later = min(LOCK_SUCCESSORS.get(table, set()) & held, default="")
                if level < highest[0]:
                    later = highest[1]
                if later:
                    found.append(f"{table} (level {level}) after {later} (level {LEVELS[later]}): {source}")
                elif table in PK_ORDERED_TABLES and not source.startswith("lock "):
                    found.append(f"{table} is first taken without PK order: {source}")
                held.add(table)
                highest = max(highest, (level, table), key=lambda item: item[0])
        return found


@contextmanager
def record_purge(present=()):
    """``present``: models whose ``exists()`` opens a branch of the purge; they count as present."""
    recorder, settings = Recorder(), {}
    exists, update, execute = QuerySet.exists, QuerySet.update, SQLCompiler.execute_sql

    def delete_all(queryset):
        recorder.take(f"delete {queryset.model._meta.label}", delete_order(queryset.model), queryset.query)
        return 0, {}

    def delete_one(row, *_args, **_kwargs):
        recorder.take(f"delete {row._meta.label}", delete_order(type(row)))
        return 0, {}

    def update_rows(queryset, **values):
        recorder.take(f"update {queryset.model._meta.label}", [queryset.model._meta.db_table], queryset.query)
        return update(queryset, **values)

    def execute_sql(compiler, *args, **kwargs):
        if compiler.query.select_for_update:
            recorder.take(f"lock {compiler.query.model._meta.label}", _locked_tables(compiler.query), compiler.query)
        return execute(compiler, *args, **kwargs)

    def raw(run, sql, params, many, context):
        if found := RAW_DELETE.match(sql):
            recorder.take(f"raw delete {found[1]}", [found[1]])
            return run("SELECT 0 WHERE 1 = 0", (), False, context)
        if connection.vendor != "postgresql" and (session := SESSION.match(sql)):
            if session["call"] == "set_config":
                settings[session["name"]] = session["value"] if session["value"] is not None else params[0]
            return run("SELECT %s", (settings.get(session["name"], ""),), False, context)
        return run(sql, params, many, context)

    with ExitStack() as stack:
        for target, name, value in (
            (QuerySet, "delete", delete_all), (QuerySet, "update", update_rows), (Model, "delete", delete_one),
            (QuerySet, "exists", lambda rows: rows.model in present or exists(rows)),
            (SQLCompiler, "execute_sql", execute_sql),
        ):
            stack.enter_context(patch.object(target, name, value))
        stack.enter_context(patch("django.db.transaction.on_commit", lambda *_args, **_kwargs: None))
        stack.enter_context(connection.execute_wrapper(raw))
        yield recorder
