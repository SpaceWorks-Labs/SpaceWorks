import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("makerspaces", "0161_join_order_request_first"),
    ]

    operations = [
        migrations.CreateModel(
            name="FormVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("form_key", models.CharField(max_length=80)),
                ("revision", models.PositiveIntegerField()),
                ("schema", models.JSONField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="makerspaces.makerspace")),
            ],
            options={"ordering": ["form_key", "revision"]},
        ),
        migrations.AddConstraint(
            model_name="formversion",
            constraint=models.UniqueConstraint(fields=("makerspace", "form_key", "revision"), name="uniq_form_version_revision"),
        ),
        migrations.CreateModel(
            name="Quiz",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=200)),
                ("description", models.TextField(blank=True, default="")),
                ("schema", models.JSONField()),
                ("revision", models.PositiveIntegerField(default=1)),
                ("archived_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="quizzes", to="makerspaces.makerspace")),
            ],
            options={"ordering": ["title", "pk"]},
        ),
        migrations.AddIndex(
            model_name="quiz",
            index=models.Index(fields=["makerspace", "archived_at"], name="quiz_space_archived_idx"),
        ),
        migrations.CreateModel(
            name="QuizAttempt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.PositiveSmallIntegerField()),
                ("quiz_revision", models.PositiveIntegerField()),
                ("answers", models.TextField(blank=True, default="")),
                ("result", models.JSONField(default=dict)),
                ("status", models.CharField(choices=[("pending_review", "Awaiting staff grading"), ("passed", "Passed"), ("failed", "Failed")], max_length=16)),
                ("submitted_at", models.DateTimeField(auto_now_add=True)),
                ("graded_at", models.DateTimeField(blank=True, null=True)),
                ("graded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="makerspaces.makerspace")),
                ("membership", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="quiz_attempts", to="makerspaces.makerspacemembership")),
                ("quiz", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="attempts", to="forms_quiz.quiz")),
            ],
            options={"ordering": ["quiz_id", "membership_id", "number"]},
        ),
        migrations.AddConstraint(
            model_name="quizattempt",
            constraint=models.UniqueConstraint(fields=("quiz", "membership", "number"), name="uniq_quiz_attempt_number"),
        ),
        migrations.AddConstraint(
            model_name="quizattempt",
            constraint=models.CheckConstraint(condition=Q(("status__in", ["pending_review", "passed", "failed"])), name="quiz_attempt_status_known"),
        ),
        migrations.AddIndex(
            model_name="quizattempt",
            index=models.Index(fields=["makerspace", "status"], name="quiz_attempt_space_status_idx"),
        ),
    ]
