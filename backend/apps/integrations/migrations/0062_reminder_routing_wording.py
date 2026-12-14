"""Reminder routing settings, per-kind wording and the single-live-leg guard (FEAT-MESSAGING)."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0061_delivery_lease_token"),
        ("makerspaces", "0056_backfill_chat_channel_modules"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="ReminderRoutingSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("fallback_order", models.JSONField(blank=True, default=list)),
                ("grace_ending_enabled", models.BooleanField(default=True)),
                ("payment_pending_after_hours", models.PositiveSmallIntegerField(default=48)),
                ("application_waiting_after_days", models.PositiveSmallIntegerField(default=3)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("makerspace", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                    related_name="reminder_routing", to="makerspaces.makerspace")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="ReminderWording",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(max_length=32)),
                ("email_subject", models.CharField(blank=True, max_length=200)),
                ("email_body", models.TextField(blank=True)),
                ("short_text", models.CharField(blank=True, max_length=480)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                    related_name="reminder_wordings", to="makerspaces.makerspace")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name="reminderwording",
            constraint=models.UniqueConstraint(fields=("makerspace", "kind"), name="uniq_reminder_wording_kind"),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="single_route",
            field=models.BooleanField(default=False, db_default=False),
        ),
        migrations.AddConstraint(
            model_name="notificationdelivery",
            constraint=models.UniqueConstraint(
                condition=models.Q(("single_route", True), models.Q(("state__in", ["failed", "skipped"]), _negated=True)),
                fields=("envelope",), name="uniq_single_route_live_leg"),
        ),
    ]
