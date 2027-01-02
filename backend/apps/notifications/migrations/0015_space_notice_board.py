"""Decision 980: the space notice board (staff-posted, dated, dismissible per member)."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0014_personal_quiet_hours"),
        ("makerspaces", "0162_member_card_photo_review"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SpaceNotice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=120)),
                ("body", models.TextField(blank=True, default="", max_length=2000)),
                ("link_url", models.URLField(blank=True, default="", max_length=500)),
                ("link_label", models.CharField(blank=True, default="", max_length=60)),
                ("pinned", models.BooleanField(default=False)),
                ("image_alt", models.CharField(blank=True, default="", max_length=200)),
                ("image_asset", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name="+", to="makerspaces.makerspacepublicpageasset")),
                ("audience", models.CharField(choices=[("members", "Members"),
                                                       ("public", "Everyone (also on the public page)")],
                                              default="members", max_length=8)),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField(blank=True, null=True)),
                ("removed_at", models.DateTimeField(blank=True, null=True)),
                ("announced_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                                 to="makerspaces.makerspace")),
                ("removed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-pinned", "-starts_at", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="spacenotice",
            constraint=models.CheckConstraint(condition=Q(ends_at__isnull=True) | Q(ends_at__gt=F("starts_at")),
                                              name="space_notice_ends_after_start"),
        ),
        migrations.AddIndex(
            model_name="spacenotice",
            index=models.Index(fields=["makerspace", "removed_at", "starts_at"], name="space_notice_window_idx"),
        ),
        migrations.CreateModel(
            name="SpaceNoticeDismissal",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dismissed_at", models.DateTimeField(auto_now_add=True)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                                 to="makerspaces.makerspace")),
                ("notice", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="dismissals",
                                             to="notifications.spacenotice")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                           to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name="spacenoticedismissal",
            constraint=models.UniqueConstraint(fields=("notice", "user"), name="space_notice_dismissal_once"),
        ),
    ]
