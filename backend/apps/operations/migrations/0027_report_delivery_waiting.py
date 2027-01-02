from django.db import migrations, models


class Migration(migrations.Migration):
    """A report mail held for quiet hours is waiting, not sent (decision 2235). Existing rows keep their status."""

    dependencies = [("operations", "0026_reportrollupcursor_bucket_zones")]

    operations = [
        migrations.AlterField(
            model_name="reportdelivery",
            name="status",
            field=models.CharField(
                choices=[("waiting", "Waiting to be sent"), ("sent", "Sent"), ("failed", "Failed")], max_length=8),
        ),
    ]
