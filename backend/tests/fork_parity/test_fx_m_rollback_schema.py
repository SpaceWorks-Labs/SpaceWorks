"""Keep database defaults on columns that a previous ORM can omit."""

import json
import os
from pathlib import Path

import pytest
from django.apps import apps
from django.db import connection, migrations
from django.db.migrations.loader import MigrationLoader


# The batches identified by the audit. The release-baseline check also covers
# applications outside these batches.
AUDITED_BATCHES = {
    "accounts": 65, "integrations": 61, "inventory": 15, "machines": 27, "makerspaces": 161, "shop": 7,
}


def test_audited_nonnullable_added_fields_have_persistent_database_defaults():
    loader = MigrationLoader(None, load=False)
    loader.load_disk()
    # The last word on a column counts: a later migration may repair one that was released without a default.
    final = {}
    for (app, _name), migration in sorted(loader.disk_migrations.items()):
        for operation in migration.operations:
            if isinstance(operation, (migrations.AddField, migrations.AlterField)):
                final[app, operation.model_name.lower(), operation.name] = operation.field
    missing = []
    for (app, name), migration in loader.disk_migrations.items():
        if app not in AUDITED_BATCHES or int(name.split("_", 1)[0]) < AUDITED_BATCHES[app]:
            continue
        for operation in migration.operations:
            if not isinstance(operation, migrations.AddField) or operation.field.null:
                continue
            current = apps.get_model(app, operation.model_name)._meta.get_field(operation.name)
            migrated = final[app, operation.model_name.lower(), operation.name]
            if not migrated.has_db_default() or not current.has_db_default():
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
    missing = sorted((table, column) for table, column in required - old_columns if table in old_tables)
    assert not missing, f"Previous release inserts cannot supply these required columns: {missing}"
