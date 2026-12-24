from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0027_report_delivery_waiting")]

    operations = [
        migrations.AddField(
            model_name="reportdelivery", name="reach",
            field=models.CharField(blank=True, db_default="", default="", max_length=64),
        ),
    ]
