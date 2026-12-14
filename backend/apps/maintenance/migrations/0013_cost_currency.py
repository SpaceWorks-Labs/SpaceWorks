from django.db import migrations, models


BACKFILL = """
ALTER TABLE maintenance_maintenancelog DISABLE TRIGGER maintenance_maintenancelog_no_update;
UPDATE maintenance_maintenancelog log
SET cost_currency = COALESCE(
    (SELECT currency FROM payments_ledgerentry entry
     WHERE entry.makerspace_id = machine.makerspace_id AND entry.kind = 'expense'
       AND entry.source_kind = 'maintenance.log' AND entry.source_id = log.id::text
     ORDER BY entry.voided_at NULLS FIRST, entry.id DESC LIMIT 1),
    (SELECT default_currency FROM payments_makerspacepaymentsettings settings
     WHERE settings.makerspace_id = machine.makerspace_id),
    'usd'
)
FROM machines_machine machine
WHERE log.machine_id = machine.id AND log.cost IS NOT NULL;
ALTER TABLE maintenance_maintenancelog ENABLE TRIGGER maintenance_maintenancelog_no_update;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("maintenance", "0012_money_three_decimals"),
        ("payments", "0051_ledgerentry_plural"),
    ]

    operations = [
        migrations.AddField("maintenancelog", "cost_currency", models.CharField(blank=True, default="", max_length=3)),
        migrations.RunSQL(BACKFILL, migrations.RunSQL.noop),
    ]
