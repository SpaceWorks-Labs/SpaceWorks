"""At-most-once platform announcement mail: per-recipient claim rows (line-spaces-03-r2, O5)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("space_controls", "0002_schedule_and_announcement_delivery"),
    ]

    operations = [
        migrations.CreateModel(
            name="PlatformAnnouncementEmailClaim",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("recipient_id", models.PositiveBigIntegerField()),
                ("claimed_at", models.DateTimeField()),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("result", models.CharField(blank=True, default="", max_length=32)),
                ("retried", models.BooleanField(default=False)),
                ("announcement", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="email_claims",
                    to="space_controls.platformannouncement")),
            ],
            options={
                "constraints": [models.UniqueConstraint(
                    fields=("announcement", "recipient_id"), name="uniq_announcement_email_claim")],
            },
        ),
    ]
