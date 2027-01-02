"""Run one import and learn everything it refuses, not only the first thing.

An import stops at its first refusal, as it must. A test that walks through every model then tells one fault per
run. Here every step that can refuse a row is asked about all of them, and the answers are collected.

`stand_in` lets the same walk run without PostgreSQL: it replaces the few statements of the importer that only
PostgreSQL knows (its temporary tables and sequences). It proves nothing about triggers, constraints or types.
"""
import re
import sqlite3
import traceback
from contextlib import contextmanager, nullcontext
from datetime import datetime

from django.db import connection, transaction
from django.db.models import Max

from apps.tenant_migration import materialization, materialization_rows, pk_maps, raw_repository, verification
from apps.tenant_migration.unique_values import collision_policy


def _place(error):
    frames = [frame for frame in traceback.extract_tb(error.__traceback__) if "tenant_migration" in frame.filename]
    return " < ".join(f"{re.split(r'[\\/]', frame.filename)[-1]}:{frame.lineno}" for frame in frames[-3:][::-1])


class Refusals(list):
    def note(self, step, label, error):
        line = f"{label} ({step}): {type(error).__name__}: {error} [{_place(error)}]"
        if line not in self:
            self.append(line)

    def text(self):
        return f"{len(self)} refusals:\n" + "\n".join(self)


def _every_generator(model, row, target, refusals):
    """Ask for a new value of every kind, also where no value clashes: the real ones differ per server."""
    for field in model._meta.local_concrete_fields:
        policy = collision_policy(model._meta.label, field.name)
        generator = policy.generator if policy else None
        if generator is None or getattr(generator, "refuses_collision", False) or row[field.column] is None:
            continue
        try:
            generator(row, target, row[field.column])
        except Exception as error:
            refusals.note(f"new {field.name}", model._meta.label, error)


def collect_refusals(monkeypatch):
    """Patch the importer so that it goes on after a refusal; answer the list it writes them to."""
    refusals = Refusals()
    final_row, protect = materialization_rows.final_row, materialization_rows.protect_carried_unique_values
    insert_rows = raw_repository.RawImportRepository.insert_rows

    def planned(model, source, **kwargs):
        try:
            return final_row(model, source, **kwargs)
        except Exception as error:
            refusals.note("row", model._meta.label, error)
            return None

    def protected(model, row, target, fresh_values):
        _every_generator(model, row, target, refusals)
        try:
            return protect(model, row, target, fresh_values)
        except Exception as error:
            refusals.note("unique value", model._meta.label, error)
            return []

    def inserted(self, model, rows, **kwargs):
        try:
            with transaction.atomic():
                return insert_rows(self, model, rows, **kwargs)
        except Exception as error:
            refusals.note("insert", model._meta.label, error)
            return len(rows)

    monkeypatch.setattr(materialization_rows, "final_row", planned)
    monkeypatch.setattr(materialization_rows, "protect_carried_unique_values", protected)
    monkeypatch.setattr(raw_repository.RawImportRepository, "insert_rows", inserted)
    _collect_checks(monkeypatch, refusals)
    return refusals


def _collect_checks(monkeypatch, refusals):
    """Each check before the commit, and the one that compares links, one model at a time."""
    def asked(step, check):
        def ask(*args):
            try:
                with transaction.atomic():
                    check(*args)
            except Exception as error:
                refusals.note("check", step, error)
        return ask

    for name in [name for name in vars(verification) if name.startswith("_verify_")]:
        monkeypatch.setattr(verification, name, asked(name, getattr(verification, name)))
    compare = verification._verify_reference_remaps

    def one_by_one(archive, models, *rest):
        for model in models:
            compare(archive, [model], *rest)

    monkeypatch.setattr(verification, "_verify_reference_remaps", one_by_one)


def import_everything(refusals, *args, **kwargs):
    """The import; its own refusal joins the collected ones, and all of them are told together."""
    try:
        result = materialization.materialize_tenant(*args, **kwargs)
    except Exception as error:
        if not refusals:
            raise
        refusals.note("import", "the move", error)
    assert refusals == [], refusals.text()
    return result


def _portable_sql(execute, sql, params, many, context):
    statement = sql.strip()
    if statement.upper().startswith("SET "):
        return None
    if statement == "SELECT transaction_timestamp()":
        sql = "SELECT strftime('%%Y-%%m-%%dT%%H:%%M:%%f+00:00') AS \"t [aware]\""
        return execute(sql.replace("%%", "%"), None, many, context)
    if "nextval(pg_get_serial_sequence" in statement:
        table, column = params[:2]
        sql = f'SELECT max(5000, coalesce(max("{column}"), 0)) + 1 + abs(random() % 1000000) FROM "{table}"'
        return execute(sql, None, many, context)
    if statement.upper().startswith("CREATE TEMPORARY TABLE"):
        name = re.search(r"TABLE (?:IF NOT EXISTS )?(\w+)", statement).group(1)
        execute(f"DROP TABLE IF EXISTS temp.{name}", None, False, context)
        sql = statement.replace("IF NOT EXISTS ", "").replace("ON COMMIT DROP", "").replace("jsonb", "text")
    elif "::" in sql:
        sql = re.sub(r"::[a-z_]+(\[\])*", "", sql)
    return execute(sql, params, many, context)


@contextmanager
def _sqlite(monkeypatch):
    sqlite3.register_converter("aware", lambda value: datetime.fromisoformat(value.decode()))
    given = {}

    def add(self, model, mappings):
        with self.connection.cursor() as cursor:
            cursor.executemany(f"INSERT INTO {pk_maps.TABLE_NAME} VALUES (%s, %s, %s)", [
                [model._meta.label, str(source), str(target)] for source, target in mappings])

    def reserve(self, model, count):
        if not isinstance(model._meta.pk, pk_maps.AUTO_PK_FIELD_TYPES):
            return [model._meta.pk.get_default() for _index in range(count)]
        first = max(given.get(model, 5000), model._base_manager.aggregate(top=Max("pk"))["top"] or 0) + 1
        given[model] = first + count - 1
        return list(range(first, first + count))

    def existing(self, model):
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT target_pk FROM {pk_maps.TABLE_NAME} WHERE model_label = %s", [model._meta.label])
            return model._base_manager.filter(pk__in=[row[0] for row in cursor.fetchall()]).count()

    monkeypatch.setattr(pk_maps.TransactionPkMap, "_insert_mapping_batch", add)
    monkeypatch.setattr(pk_maps.TransactionPkMap, "_reserve_target_pks", reserve)
    monkeypatch.setattr(pk_maps.TransactionPkMap, "existing_target_count", existing)
    monkeypatch.setattr(raw_repository, "_assert_tenant_import_fence", lambda _connection: None)
    with connection.execute_wrapper(_portable_sql):
        yield


def stand_in(monkeypatch):
    return _sqlite(monkeypatch) if connection.vendor == "sqlite" else nullcontext()
