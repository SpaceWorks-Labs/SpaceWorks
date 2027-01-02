from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0016_wallet_push_failure")]

    operations = [
        migrations.AddField("carddesign", "event_reconcile_due_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("cardphotobatch", "cleanup_retry_at", models.DateTimeField(blank=True, null=True)),
    ]
