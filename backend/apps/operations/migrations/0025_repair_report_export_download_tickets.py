from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("operations", "0024_report_export_download_tickets")]

    operations = [
        # The previously deployed 0024 removed the legacy column and omitted the SQL default.
        # The current 0024 already declares both in Django's state.
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    """
                    ALTER TABLE operations_reportexportjob
                        ADD COLUMN IF NOT EXISTS download_ticket_id varchar(32) NULL;
                    DO $repair$
                    BEGIN
                        IF NOT (
                            SELECT atthasdef FROM pg_attribute
                            WHERE attrelid = 'operations_reportexportjob'::regclass
                              AND attname = 'download_tickets'
                        ) THEN
                            ALTER TABLE operations_reportexportjob
                                ALTER COLUMN download_tickets SET DEFAULT '{}'::jsonb;
                        END IF;
                    END;
                    $repair$;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
        ),
    ]
