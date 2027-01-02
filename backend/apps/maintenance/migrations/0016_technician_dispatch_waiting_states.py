from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("maintenance", "0015_issue_report_machine_source")]

    operations = [
        migrations.AlterField(
            model_name="techniciandispatch",
            name="status",
            field=models.CharField(
                max_length=10,
                choices=[("queued", "Waiting to be sent"), ("sending", "Being sent"),
                         ("delivered", "Delivered"), ("failed", "Failed")],
            ),
        ),
    ]
