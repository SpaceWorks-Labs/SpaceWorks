from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0020_stock_transfer_idempotency")]

    operations = [
        migrations.CreateModel(
            name="ReportFileCleanup",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source_makerspace_id", models.PositiveBigIntegerField()),
                ("object_key", models.CharField(max_length=255, unique=True)),
                ("next_attempt_at", models.DateTimeField(db_index=True)),
            ],
        ),
    ]
