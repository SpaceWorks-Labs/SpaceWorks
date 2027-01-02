from datetime import timedelta

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

from apps.operations.models_report_exports import ReportExportJob


def _ticket_columns(cursor):
    cursor.execute(
        """
        SELECT column_name, data_type, character_maximum_length, is_nullable, column_default
        FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'operations_reportexportjob'
          AND column_name IN ('download_ticket_id', 'download_tickets')
        ORDER BY column_name
        """
    )
    return cursor.fetchall()


def _ticket_default_oid(cursor):
    cursor.execute(
        """
        SELECT definition.oid
        FROM pg_attrdef AS definition
        JOIN pg_attribute AS attribute
          ON attribute.attrelid = definition.adrelid AND attribute.attnum = definition.adnum
        WHERE attribute.attrelid = 'operations_reportexportjob'::regclass
          AND attribute.attname = 'download_tickets'
        """
    )
    return cursor.fetchone()[0]


@pytest.mark.django_db
@pytest.mark.parametrize("old_schema", [False, True], ids=["fresh-schema-no-op", "deployed-0024-repair"])
def test_report_export_ticket_migration_converges_on_both_schema_histories(old_schema):
    loader = MigrationLoader(connection)
    repair = loader.get_migration("operations", "0025_repair_report_export_download_tickets")
    state = loader.project_state(repair.dependencies)
    legacy = loader.project_state([
        ("operations", "0023_report_export_aggregate_and_browser_download"),
    ]).apps.get_model("operations", "ReportExportJob")
    expiry = timezone.now() + timedelta(minutes=10)
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    job = ReportExportJob.objects.create(
        report_key="recently-added", object_key="reports/existing", expires_at=expiry,
        download_ticket_id=None if old_schema else "legacy-ticket", download_tickets={"live-ticket": 123},
    )

    with connection.cursor() as cursor:
        expected_columns = [
            ("download_ticket_id", "character varying", 32, "YES", None),
            ("download_tickets", "jsonb", None, "NO", "'{}'::jsonb"),
        ]
        assert _ticket_columns(cursor) == expected_columns
        original_default_oid = _ticket_default_oid(cursor)
        if old_schema:
            cursor.execute(
                """
                ALTER TABLE operations_reportexportjob
                    DROP COLUMN download_ticket_id,
                    ALTER COLUMN download_tickets DROP DEFAULT
                """
            )
    with connection.schema_editor() as editor:
        repair.apply(state, editor)
    with connection.cursor() as cursor:
        assert _ticket_columns(cursor) == expected_columns
        if not old_schema:
            assert _ticket_default_oid(cursor) == original_default_oid

    job.refresh_from_db()
    assert job.download_ticket_id == (None if old_schema else "legacy-ticket")
    assert job.download_tickets == {"live-ticket": 123}
    created = legacy.objects.create(
        report_key="recently-added", object_key="reports/legacy-insert", expires_at=expiry,
    )
    assert (created.download_ticket_id, ReportExportJob.objects.get(pk=created.pk).download_tickets) == ("", {})
