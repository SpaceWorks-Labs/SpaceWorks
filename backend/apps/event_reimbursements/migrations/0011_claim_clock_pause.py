from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("event_reimbursements", "0010_required_stage_ceiling")]
    operations = [
        migrations.AddField("reimbursementprogramme", "clock_paused_at", models.DateTimeField(null=True, blank=True)),
    ]
