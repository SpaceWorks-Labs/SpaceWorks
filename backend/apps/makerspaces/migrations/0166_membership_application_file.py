"""Decision 989: the private store behind application-form file questions."""
import apps.forms_schema.validation
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("makerspaces", "0165_teammate_consent"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MembershipApplicationFile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("question_id", models.CharField(max_length=64)),
                ("purpose", models.CharField(choices=[("application_form_file", "application_form_file")],
                                             default="application_form_file", max_length=32)),
                ("state", models.CharField(choices=[("ready", "Ready"), ("attached", "Attached"),
                                                    ("deleting", "Deleting")],
                                           default="ready", max_length=12)),
                ("generation", models.PositiveBigIntegerField(default=1)),
                ("expected_bytes", models.PositiveBigIntegerField()),
                ("actual_bytes", models.PositiveBigIntegerField(blank=True, null=True)),
                ("declared_mime", models.CharField(max_length=100)),
                ("canonical_mime", models.CharField(blank=True, default="", max_length=100)),
                ("sha256", models.CharField(blank=True, default="", max_length=64)),
                ("object_key", models.CharField(max_length=500, unique=True)),
                ("scan_status", models.CharField(default="pending", max_length=8)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("ready_at", models.DateTimeField(blank=True, null=True)),
                ("attached_at", models.DateTimeField(blank=True, null=True)),
                ("makerspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name="application_files", to="makerspaces.makerspace")),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                            related_name="application_files", to=settings.AUTH_USER_MODEL)),
                ("request", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                              related_name="files", to="makerspaces.membershiprequest")),
            ],
        ),
        migrations.AddIndex(model_name="membershipapplicationfile", index=models.Index(
            fields=["makerspace", "owner", "state"], name="appfile_owner_state_idx")),
        migrations.AddConstraint(model_name="membershipapplicationfile", constraint=models.CheckConstraint(
            condition=models.Q(("purpose", "application_form_file")), name="appfile_purpose")),
        migrations.AddConstraint(model_name="membershipapplicationfile", constraint=models.CheckConstraint(
            condition=models.Q(("expected_bytes__gt", 0), ("expected_bytes__lte", 10485760)), name="appfile_size")),
        migrations.AddConstraint(model_name="membershipapplicationfile", constraint=models.CheckConstraint(
            condition=models.Q(("generation__gte", 1)), name="appfile_generation")),
        migrations.AddConstraint(model_name="membershipapplicationfile", constraint=models.CheckConstraint(
            condition=models.Q(("state__in", ("ready", "attached")), _negated=True) | models.Q(
                ("actual_bytes", models.F("expected_bytes")), ("actual_bytes__isnull", False),
                ("canonical_mime__in", ("application/pdf", "image/jpeg", "image/png", "image/webp")),
                ("scan_status__in", ("clean", "skipped")),
                ("sha256__regex", "^[a-f0-9]{64}$")), name="appfile_ready_integrity")),
        migrations.AddConstraint(model_name="membershipapplicationfile", constraint=models.CheckConstraint(
            condition=models.Q(("state", "ready")) | models.Q(("request__isnull", False))
            | models.Q(("state", "deleting")), name="appfile_attached_has_request")),
        # File questions are legal in an application form: the model validators now validate it as that context.
        migrations.AlterField(model_name="makerspacemembershipsettings", name="application_schema",
                              field=models.JSONField(blank=True, default=None, null=True, validators=[
                                  apps.forms_schema.validation.validate_application_schema])),
        migrations.AlterField(model_name="membershipplan", name="application_schema",
                              field=models.JSONField(blank=True, default=None, null=True, validators=[
                                  apps.forms_schema.validation.validate_application_schema])),
    ]
