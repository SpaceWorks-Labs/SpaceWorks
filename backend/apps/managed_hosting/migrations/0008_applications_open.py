from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("managed_hosting", "0007_billing_notice_configuration"),
    ]

    operations = [
        migrations.AddField(
            model_name="platformhostingbillingsettings",
            name="applications_open",
            field=models.BooleanField(default=True),
        ),
    ]
