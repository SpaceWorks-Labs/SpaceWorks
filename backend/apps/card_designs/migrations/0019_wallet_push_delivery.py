from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0018_staff_card_revoke_reason_codes")]

    operations = [
        migrations.AddField(
            model_name="walletpass",
            name="push_attempts",
            field=models.PositiveSmallIntegerField(db_default=0, default=0),
        ),
        migrations.AddField(
            model_name="walletdeviceregistration",
            name="push_pending",
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
