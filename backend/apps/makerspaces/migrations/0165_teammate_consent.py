"""SECURITY-REVIEW-JOIN F-4: teammate notices, minor invitations and the per-pair block."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def _seen_existing(apps, _schema_editor):
    apps.get_model("makerspaces", "ProjectTeammate").objects.filter(seen_at__isnull=True).update(seen_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [
        ("makerspaces", "0164_membership_freeze_lost_found"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name="projectteammate", name="seen_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(_seen_existing, migrations.RunPython.noop),
        migrations.CreateModel(
            name="ProjectInvite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("invited_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="invites",
                                              to="makerspaces.accountproject")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name="project_invites", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("created_at", "id")},
        ),
        migrations.CreateModel(
            name="TeammateBlock",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                            related_name="teammate_blocks_set", to=settings.AUTH_USER_MODEL)),
                ("person", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name="teammate_blocks", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("created_at", "id")},
        ),
        migrations.AddConstraint(model_name="projectinvite", constraint=models.UniqueConstraint(
            fields=("project", "user"), name="project_invite_unique")),
        migrations.AddConstraint(model_name="teammateblock", constraint=models.UniqueConstraint(
            fields=("owner", "person"), name="teammate_block_unique")),
    ]
