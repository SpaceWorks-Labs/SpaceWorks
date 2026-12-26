from django.db import migrations, models


class Migration(migrations.Migration):
    """Code from before the added column must still be able to insert after a failed update goes back."""

    dependencies = [("data_export", "0003_staff_prepared_export")]

    operations = [
        migrations.AlterField(
            "dataexportjob", "prepared_by_staff", models.BooleanField(db_default=False, default=False)),
    ]
