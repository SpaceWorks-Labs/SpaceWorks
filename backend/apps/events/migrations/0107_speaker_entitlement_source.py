"""A speaker's check-in access gets its own entitlement source (R27 / R206)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0106_checkin_intent_sha256")]

    operations = [
        migrations.RemoveConstraint(model_name="eventgrantentitlement", name="event_entitlement_source_shape"),
        migrations.AlterField(
            model_name="eventgrantentitlement",
            name="source_kind",
            field=models.CharField(max_length=8, choices=[(x, x) for x in ("manual", "role", "shift", "speaker")]),
        ),
        migrations.AddField(
            model_name="eventgrantentitlement",
            name="speaker",
            field=models.ForeignKey(
                "events.EventSpeaker", null=True, blank=True, on_delete=django.db.models.deletion.CASCADE,
                related_name="entitlements",
            ),
        ),
        migrations.AddConstraint(
            model_name="eventgrantentitlement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(source_kind="manual", role_assignment__isnull=True, shift_signup__isnull=True,
                             speaker__isnull=True)
                    | models.Q(source_kind="role", role_assignment__isnull=False, shift_signup__isnull=True,
                               speaker__isnull=True)
                    | models.Q(source_kind="shift", role_assignment__isnull=True, shift_signup__isnull=False,
                               speaker__isnull=True)
                    | models.Q(source_kind="speaker", role_assignment__isnull=True, shift_signup__isnull=True,
                               speaker__isnull=False)
                ),
                name="event_entitlement_source_shape",
            ),
        ),
        migrations.AddConstraint(
            model_name="eventgrantentitlement",
            constraint=models.UniqueConstraint(
                fields=["speaker"], condition=models.Q(revoked_at__isnull=True, source_kind="speaker"),
                name="event_entitlement_live_speaker",
            ),
        ),
    ]
