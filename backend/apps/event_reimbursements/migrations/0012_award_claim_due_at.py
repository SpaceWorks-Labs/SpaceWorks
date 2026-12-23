from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("event_reimbursements", "0011_claim_clock_pause")]
    operations = [
        migrations.AddField("grantaward", "claim_due_at", models.DateTimeField(null=True)),
    ]
