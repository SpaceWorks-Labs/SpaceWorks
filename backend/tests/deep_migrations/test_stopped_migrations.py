"""An update that stops in a migration with ``atomic = False`` finishes on the next run (migration-rerun). No database.

Django records such a migration only after its last step, so the next run does every step again.
"""
from contextlib import contextmanager
from importlib import import_module
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from django.db import connections, migrations, models
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ModelState, ProjectState

from apps.core.repeatable_migrations import AddConstraintOnce, AddFieldOnce, AddIndexConcurrentlyOnce

# Data steps of a non-atomic migration, and why each may run twice. Read the function before you add a line.
REPEATABLE_DATA_STEPS = {
    ("integrations", "0042_notification_history_conversion", "copy"):
        "One transaction per old row; a copied row has a mapping and is skipped, and copied_at ends the whole step.",
    ("makerspaces", "0169_backfill_renewal_credit", "backfill"):
        "One transaction per term; a linked, restored or held term is not picked or changed again.",
    ("makerspaces", "0178_membership_request_vouch_code", "backfill"):
        "One update per request; only requests that still have no code are picked.",
    ("notifications", "0009_envelope_push_conversion", "convert"):
        "One transaction per push row; a mapped row is skipped, and the preferences only lose switched-off channels.",
}


def one_plain_column(field):
    # Anything more (index, foreign key, dropping the default) is a second statement that a stop can lose.
    return not (field.remote_field or field.db_index or field.unique or field.db_comment) and (
        field.null or field.has_db_default())


def unsafe_steps(migration):
    """The steps of a non-atomic migration that would fail, or work twice, when they run again."""
    if migration.atomic:
        return []
    found = []
    for step in migration.operations:
        if isinstance(step, AddFieldOnce):
            safe = one_plain_column(step.field)
        elif isinstance(step, migrations.RunPython):
            safe = (migration.app_label, migration.name, step.code.__name__) in REPEATABLE_DATA_STEPS
        elif isinstance(step, migrations.SeparateDatabaseAndState):
            safe = not step.database_operations
        else:
            safe = isinstance(step, (AddConstraintOnce, AddIndexConcurrentlyOnce))
        if not safe:
            found.append(f"{migration.app_label}.{migration.name}: {step.describe()}")
    return found


def test_every_non_atomic_migration_can_run_again():
    disk = MigrationLoader(None).disk_migrations
    ours = [row for row in disk.values() if row.__module__.startswith("apps.") and not row.atomic]
    assert {("makerspaces", "0178_membership_request_vouch_code"), ("audit", "0011_venue_fee_payment_index")} <= {
        (row.app_label, row.name) for row in ours}
    assert not [line for row in ours for line in unsafe_steps(row)], (
        "Use apps/core/repeatable_migrations.py, or make the data step continue where it stopped and give the reason.")
    steps = {(row.app_label, row.name, step.code.__name__) for row in ours for step in row.operations
             if isinstance(step, migrations.RunPython)}
    assert set(REPEATABLE_DATA_STEPS) == steps, "a reason names a step that is gone"


def test_the_guard_finds_steps_that_cannot_run_again():
    text = {"max_length": 8, "default": ""}

    class Bad(migrations.Migration):
        atomic = False
        operations = [
            migrations.AddField("thing", "code", models.CharField(db_default="", **text)),
            AddFieldOnce("thing", "kind", models.CharField(**text)),
            AddFieldOnce("thing", "slug", models.CharField(db_default="", db_index=True, **text)),
            migrations.RunPython(lambda apps, editor: None),
            migrations.RunSQL("SELECT 1"),
        ]

    assert len(unsafe_steps(Bad("0001_bad", "things"))) == 5
    Bad.atomic = True
    assert unsafe_steps(Bad("0001_bad", "things")) == []


# 0178, run for real on SQLite in memory: the same operations, a small table.
VOUCH = import_module("apps.makerspaces.migrations.0178_membership_request_vouch_code")
STATES = ["requested", "held", "rejected", "invited"]


@contextmanager
def small_database(blocker):
    alias = "stopped_migration"
    settings = {**connections["default"].settings_dict, "ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:",
                "OPTIONS": {}, "TIME_ZONE": None}
    with blocker.unblock():
        connections[alias] = connection = DatabaseWrapper(settings, alias)
        try:
            state = ProjectState()
            state.add_model(ModelState("makerspaces", "MembershipRequest", [
                ("id", models.BigAutoField(primary_key=True)), ("makerspace", models.IntegerField()),
                ("state", models.CharField(max_length=24))]))
            Row = state.apps.get_model("makerspaces", "MembershipRequest")
            with connection.schema_editor() as editor:
                editor.create_model(Row)
            for name in STATES:
                Row.objects.using(alias).create(makerspace=1, state=name)
            yield connection, state
        finally:
            connection.close()
            del connections[alias]


def run(connection, state, steps=None):
    migration = VOUCH.Migration("0178_membership_request_vouch_code", "makerspaces")
    migration.operations = migration.operations[:steps]
    with connection.schema_editor(atomic=migration.atomic) as editor:
        migration.apply(state.clone(), editor)


def codes(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, vouch_code FROM makerspaces_membershiprequest ORDER BY id")
        return dict(cursor.fetchall())


def shape(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name")
        return cursor.fetchall()


def assert_finished(connection):
    found = codes(connection)
    assert found[3] == "" and all(len(found[pk]) == 8 for pk in (1, 2, 4))
    assert any(name == "uniq_membership_request_vouch_code" for name, _ in shape(connection))


@pytest.mark.parametrize("done", [1, 2, 3])
def test_0178_finishes_after_a_stop_behind_each_step(django_db_blocker, done):
    with small_database(django_db_blocker) as (connection, state):
        run(connection, state)
        uninterrupted = shape(connection)
    with small_database(django_db_blocker) as (connection, state):
        run(connection, state, steps=done)
        before = codes(connection)
        run(connection, state)
        assert_finished(connection)
        assert shape(connection) == uninterrupted
        assert {pk: code for pk, code in before.items() if code}.items() <= codes(connection).items()


def test_0178_continues_after_a_stop_in_the_middle_of_the_codes(django_db_blocker, monkeypatch):
    with small_database(django_db_blocker) as (connection, state):
        made = iter(["FIRSTCDE"])
        with monkeypatch.context() as patch:
            patch.setattr(VOUCH, "new_vouch_code", lambda: next(made))
            with pytest.raises((StopIteration, RuntimeError)):
                run(connection, state)
        assert sorted(codes(connection).values()) == ["", "", "", "FIRSTCDE"]
        run(connection, state)
        assert_finished(connection)
        assert codes(connection)[1] == "FIRSTCDE"


@pytest.mark.parametrize(("found", "work"), [
    (None, ["add"]), ((False,), ["remove", "add"]), ((True,), [])])
def test_the_audit_index_is_built_kept_or_built_again(found, work):
    step = import_module("apps.audit.migrations.0011_venue_fee_payment_index").Migration.operations[0]
    before = ProjectState()
    before.add_model(ModelState("audit", "AuditLog", [
        ("id", models.BigAutoField(primary_key=True)), ("makerspace", models.IntegerField()),
        ("meta", models.JSONField()), ("action", models.CharField(max_length=80)),
        ("target_type", models.CharField(max_length=80))]))
    after = before.clone()
    step.state_forwards("audit", after)
    asked, done = [], []

    @contextmanager
    def cursor():
        yield SimpleNamespace(execute=lambda sql, params: asked.append(params), fetchone=lambda: found)

    def record(name):
        def call(model, index, concurrently):
            assert concurrently and index.name == "audit_venue_fee_payment_idx"
            done.append(name)
        return call

    editor = SimpleNamespace(
        connection=SimpleNamespace(alias="default", in_atomic_block=False, cursor=cursor),
        quote_name=lambda name: f'"{name}"', add_index=record("add"), remove_index=record("remove"))
    step.database_forwards("audit", editor, before, after)
    assert done == work
    assert asked == [['"audit_venue_fee_payment_idx"', '"audit_auditlog"']]


def test_a_sealed_value_is_not_sealed_twice(settings):
    # integrations.0042 seals every stored credential again when it runs a second time.
    from apps.makerspaces.secrets import decrypt_value, encrypt_value
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    once = encrypt_value('{"auth_token": "x"}')
    assert encrypt_value(once) == once and decrypt_value(once) == '{"auth_token": "x"}'
