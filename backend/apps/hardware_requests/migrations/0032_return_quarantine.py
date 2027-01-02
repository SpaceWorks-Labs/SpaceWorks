from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hardware_requests", "0031_plain_admin_names")]

    operations = [
        migrations.AddField(
            model_name="hardwarerequestitem",
            name="quarantined_quantity",
            field=models.PositiveIntegerField(default=0),
        ),
        *[
            migrations.AddField(
                model_name="returnevent", name=name,
                field=models.CharField(max_length=64, blank=True, default=""),
            )
            for name in ("direct_operation_key", "direct_operation_digest")
        ],
    ]
