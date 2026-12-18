"""Decisions 978-982: project progress/dates, project gallery, teammates and the staff showcase hide."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("makerspaces", "0162_member_card_photo_review"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="accountproject", name="status",
            field=models.CharField(
                choices=[("in_progress", "In progress"), ("completed", "Completed"), ("paused", "Paused")],
                default="in_progress", db_default="in_progress", max_length=12),
        ),
        migrations.AddField(
            model_name="accountproject", name="started_on", field=models.DateField(blank=True, null=True)),
        migrations.AddField(
            model_name="accountproject", name="finished_on", field=models.DateField(blank=True, null=True)),
        migrations.CreateModel(
            name="ProjectImage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image_key", models.CharField(max_length=500)),
                ("caption", models.CharField(blank=True, default="", max_length=200)),
                ("position", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="gallery",
                                              to="makerspaces.accountproject")),
            ],
            options={"ordering": ("position", "id")},
        ),
        migrations.CreateModel(
            name="ProjectTeammate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("added_at", models.DateTimeField(auto_now_add=True)),
                ("added_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                               related_name="+", to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="teammates",
                                              to="makerspaces.accountproject")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name="project_teamships", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("added_at", "id")},
        ),
        migrations.AddConstraint(
            model_name="projectteammate",
            constraint=models.UniqueConstraint(fields=("project", "user"), name="project_teammate_unique"),
        ),
        migrations.CreateModel(
            name="ShowcaseHide",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("skill", "Skill"), ("project", "Project")], max_length=8)),
                ("skill_key", models.CharField(blank=True, default="", max_length=60)),
                ("project_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("reason", models.CharField(blank=True, default="", max_length=300)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("hidden_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                related_name="+", to=settings.AUTH_USER_MODEL)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name="showcase_hides", to="makerspaces.makerspace")),
                ("membership", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                                 related_name="showcase_hides",
                                                 to="makerspaces.makerspacemembership")),
            ],
        ),
        migrations.AddConstraint(
            model_name="showcasehide",
            constraint=models.UniqueConstraint(condition=models.Q(("kind", "skill")),
                                               fields=("makerspace", "membership", "skill_key"),
                                               name="showcase_hide_skill_unique"),
        ),
        migrations.AddConstraint(
            model_name="showcasehide",
            constraint=models.UniqueConstraint(condition=models.Q(("kind", "project")),
                                               fields=("makerspace", "project_id"),
                                               name="showcase_hide_project_unique"),
        ),
        migrations.AddConstraint(
            model_name="showcasehide",
            constraint=models.CheckConstraint(condition=(
                models.Q(kind="skill", membership__isnull=False, project_id__isnull=True)
                & ~models.Q(skill_key="")
            ) | models.Q(kind="project", project_id__isnull=False, membership__isnull=True, skill_key=""),
                name="showcase_hide_shape"),
        ),
    ]
