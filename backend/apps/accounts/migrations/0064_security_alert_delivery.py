from django.db import migrations, models


def retain_history(apps, schema_editor):
    alert = apps.get_model("accounts", "SecurityAlert")
    # A previously minted nonce proves neither delivery nor nonacceptance. Never replay it.
    alert.objects.exclude(nonce_digest__startswith="p").update(delivery_state="held")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0063_restricted_member_device_grants")]
    operations = [
        migrations.AddField("securityalert", "delivery_state", models.CharField(default="queued", editable=False, max_length=12)),
        migrations.AddField("securityalert", "attempt_id", models.UUIDField(editable=False, null=True)),
        migrations.AddField("securityalert", "delivery_attempts", models.PositiveSmallIntegerField(default=0, editable=False)),
        migrations.AddField("securityalert", "delivery_retry_at", models.DateTimeField(editable=False, null=True)),
        migrations.RunPython(retain_history, migrations.RunPython.noop),
    ]
