from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0016_space_notice_unit")]

    operations = [
        migrations.AddField(
            model_name="notificationinboxrow",
            name="written_for",
            field=models.CharField(blank=True, choices=[("recipient", "recipient"), ("staff", "staff")],
                                   db_default="", default="", max_length=9),
        ),
    ]
