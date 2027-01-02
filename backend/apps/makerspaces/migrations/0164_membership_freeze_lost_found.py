"""Decision 980 (COMP-4): membership pause (freeze) and lost and found."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q


def _user(_name):
    return models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                             to=settings.AUTH_USER_MODEL)


class Migration(migrations.Migration):
    dependencies = [
        ("makerspaces", "0163_profile_showcase"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MembershipFreeze",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("active", "Paused"), ("resumed", "Resumed")],
                                            default="active", max_length=8)),
                ("starts_at", models.DateTimeField()),
                ("resume_at", models.DateTimeField()),
                ("resumed_at", models.DateTimeField(blank=True, null=True)),
                ("shifted_seconds", models.PositiveBigIntegerField(blank=True, null=True)),
                ("reason", models.CharField(blank=True, default="", max_length=200)),
                ("requested_by_member", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", _user("created_by")),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                                 to="makerspaces.makerspace")),
                ("membership", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name="freezes", to="makerspaces.makerspacemembership")),
                ("resumed_by", _user("resumed_by")),
                ("term", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                           related_name="freezes", to="makerspaces.membershipterm")),
            ],
            options={"ordering": ["-starts_at", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="membershipfreeze",
            constraint=models.UniqueConstraint(condition=Q(status="active"), fields=("membership",),
                                               name="membership_freeze_one_active"),
        ),
        migrations.AddConstraint(
            model_name="membershipfreeze",
            constraint=models.CheckConstraint(condition=Q(resume_at__gt=F("starts_at")),
                                              name="membership_freeze_resume_after"),
        ),
        migrations.AddConstraint(
            model_name="membershipfreeze",
            constraint=models.CheckConstraint(
                condition=Q(status="active", resumed_at__isnull=True) | Q(status="resumed", resumed_at__isnull=False),
                name="membership_freeze_resumed_consistent"),
        ),
        migrations.AddIndex(
            model_name="membershipfreeze",
            index=models.Index(fields=["makerspace", "status", "resume_at"], name="membership_freeze_due_idx"),
        ),
        migrations.CreateModel(
            name="LostFoundItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("description", models.CharField(max_length=160)),
                ("details", models.CharField(blank=True, default="", max_length=500)),
                ("found_on", models.DateField()),
                ("found_location", models.CharField(blank=True, default="", max_length=120)),
                ("status", models.CharField(choices=[("found", "Found"), ("claimed", "Claimed"),
                                                     ("disposed", "Disposed")], default="found", max_length=10)),
                ("claim_requested_at", models.DateTimeField(blank=True, null=True)),
                ("claim_note", models.CharField(blank=True, default="", max_length=200)),
                ("claimed_by_name", models.CharField(blank=True, default="", max_length=80)),
                ("claimed_at", models.DateTimeField(blank=True, null=True)),
                ("disposed_at", models.DateTimeField(blank=True, null=True)),
                ("disposal_note", models.CharField(blank=True, default="", max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("claim_requested_by", _user("claim_requested_by")),
                ("claimed_by", _user("claimed_by")),
                ("logged_by", _user("logged_by")),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                                 to="makerspaces.makerspace")),
                ("resolved_by", _user("resolved_by")),
            ],
            options={"ordering": ["-found_on", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="lostfounditem",
            constraint=models.CheckConstraint(
                condition=(Q(status="found", claimed_at__isnull=True, disposed_at__isnull=True)
                           | Q(status="claimed", claimed_at__isnull=False, disposed_at__isnull=True)
                           | Q(status="disposed", disposed_at__isnull=False, claimed_at__isnull=True)),
                name="lost_found_status_consistent"),
        ),
        migrations.AddIndex(
            model_name="lostfounditem",
            index=models.Index(fields=["makerspace", "status", "found_on"], name="lost_found_status_idx"),
        ),
    ]
