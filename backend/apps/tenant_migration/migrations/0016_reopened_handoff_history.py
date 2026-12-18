import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenant_migration", "0015_selfhost_move_request")]

    operations = [
        migrations.AlterModelOptions(
            name="migrationpairing",
            options={"ordering": ("-approved_at", "-pk")},
        ),
        migrations.RemoveConstraint(
            model_name="migratedouthandoff",
            name="uniq_migrated_out_handoff_binding",
        ),
        migrations.AlterField(
            model_name="migratedouthandoff",
            name="source_tenant",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="migration_handoffs",
                to="makerspaces.makerspace",
            ),
        ),
        migrations.AddConstraint(
            model_name="migratedouthandoff",
            constraint=models.UniqueConstraint(
                fields=("source_tenant",),
                condition=models.Q(reopened_at__isnull=True),
                name="uniq_active_migrated_out_handoff",
            ),
        ),
    ]
