"""Keep database defaults on columns that a previous ORM can omit."""

import json
import os
from pathlib import Path

import pytest
from django.apps import apps
from django.db import connection, migrations
from django.db.migrations.loader import MigrationLoader


# Each application that added a column after 0.9.3, from its first migration after that release.
# The rollback rehearsal below checks the real schema as well.
AUDITED_BATCHES = {
    "accounts": 27, "backup": 27, "bookings": 12, "boxes": 12, "data_export": 2, "devices": 5,
    "encryption": 8, "events": 26, "evidence": 8, "hardware_requests": 30, "integrations": 31,
    "inventory": 15, "machines": 27, "maintenance": 4, "makerspaces": 88, "notifications": 4,
    "operations": 14, "organizations": 4, "payments": 22, "presence": 3, "procurement": 9,
    "shop": 7, "tenant_migration": 11, "warranty": 4,
}
# A default cannot express these; the named migration keeps an old insert working another way.
FILLED_BY_TRIGGER = {
    ("events", "eventattendancecertificate", "event"): "0115_rollback_defaults",
    ("presence", "presencesession", "account"): "0009_rollback_defaults",
}
# The same for the database itself: filled by a trigger, or a table 0.9.3 cannot insert into at all
# (it writes two columns that tenant_migration 0013 renamed and removed).
NO_DEFAULT_COLUMNS = {
    ("events_eventattendancecertificate", "event_id"),
    ("tenant_migration_tenantdumpcapture", "tenant_recipients"),
}


def test_audited_nonnullable_added_fields_have_persistent_database_defaults():
    loader = MigrationLoader(None, load=False)
    loader.load_disk()
    # The last word on a column counts: a later migration may repair one that was released without a default.
    # A table made after the release has no old code that inserts into it.
    final, new_tables = {}, set()
    for (app, name), migration in sorted(loader.disk_migrations.items()):
        for operation in migration.operations:
            if isinstance(operation, (migrations.AddField, migrations.AlterField)):
                final[app, operation.model_name.lower(), operation.name] = operation.field
            elif isinstance(operation, migrations.CreateModel) and app in AUDITED_BATCHES:
                if int(name.split("_", 1)[0]) >= AUDITED_BATCHES[app]:
                    new_tables.add((app, operation.name.lower()))
    missing = []
    for (app, name), migration in loader.disk_migrations.items():
        if app not in AUDITED_BATCHES or int(name.split("_", 1)[0]) < AUDITED_BATCHES[app]:
            continue
        for operation in migration.operations:
            if not isinstance(operation, migrations.AddField):
                continue
            key = (app, operation.model_name.lower(), operation.name)
            migrated = final[key]
            if key[:2] in new_tables or migrated.many_to_many or migrated.null:
                continue
            if key in FILLED_BY_TRIGGER:
                assert (app, FILLED_BY_TRIGGER[key]) in loader.disk_migrations
                continue
            current = apps.get_model(app, operation.model_name)._meta.get_field(operation.name)
            if not current.null and not (migrated.has_db_default() and current.has_db_default()):
                missing.append(f"{app}.{name}: {operation.model_name}.{operation.name}")
    assert not missing, f"Add a database default for rollback compatibility: {sorted(missing)}"


@pytest.mark.django_db
def test_previous_release_tables_accept_inserts_that_omit_new_columns():
    baseline = os.environ.get("SPACEWORKS_ROLLBACK_SCHEMA")
    if not baseline:
        pytest.skip("The rollback rehearsal supplies the previous release's column inventory.")
    old_columns = {tuple(row) for row in json.loads(Path(baseline).read_text(encoding="utf-8"))}
    assert ("accounts_user", "id") in old_columns
    old_tables = {table for table, _column in old_columns}
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND is_nullable = 'NO'
              AND column_default IS NULL
              AND is_identity = 'NO'
              AND is_generated = 'NEVER'
            """
        )
        required = set(cursor.fetchall())
    missing = sorted((table, column) for table, column in required - old_columns - NO_DEFAULT_COLUMNS
                     if table in old_tables)
    assert not missing, f"Previous release inserts cannot supply these required columns: {missing}"


def test_the_rehearsal_names_the_same_columns():
    script = Path(__file__).resolve().parents[3] / "scripts/ci/install-rehearsal-rollback.sh"
    if not script.is_file():
        pytest.skip("Requires the host installer source.")
    text = script.read_text(encoding="utf-8")
    assert all(f"('public', '{table}', '{column}')" in text for table, column in NO_DEFAULT_COLUMNS)


@pytest.mark.django_db
def test_the_certificate_event_is_filled_by_a_trigger():
    if connection.vendor != "postgresql":
        pytest.skip("Triggers are PostgreSQL.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgname = 'events_certificate_fill_event'")
        assert cursor.fetchone()[0] == 1
