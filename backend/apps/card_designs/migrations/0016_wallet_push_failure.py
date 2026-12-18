from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0015_cardjob_programme_invites")]

    operations = [
        migrations.AddField(
            model_name="walletpass",
            name="last_push_failed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
