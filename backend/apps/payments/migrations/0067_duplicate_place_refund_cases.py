"""A second paid event place that ``events.0043`` cancelled gets its refund case here, once and for good.

The refund sweep looks back a few days and skips closed spaces, so the case must not depend on it.
"""

from django.db import migrations, transaction

from apps.makerspaces.migration_support.duplicate_places import open_refund_cases


def open_cases(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        lines = open_refund_cases(apps, cursor)
    transaction.on_commit(lambda: [print(line, flush=True) for line in lines], using=schema_editor.connection.alias)


class Migration(migrations.Migration):
    dependencies = [("payments", "0066_manual_refund_guard_captures"),
                    ("events", "0043_events_programme_backfills")]
    operations = [migrations.RunPython(open_cases, migrations.RunPython.noop)]
