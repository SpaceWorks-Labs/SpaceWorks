"""JOIN-D: the account-level private profile photo (one row per person, the object is private)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0066_hosted_identity_providers")]

    operations = [
        migrations.CreateModel(
            name="AccountProfilePhoto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("object_key", models.CharField(max_length=300)),
                ("content_type", models.CharField(max_length=64)),
                ("size_bytes", models.PositiveBigIntegerField()),
                ("width_px", models.PositiveIntegerField(default=0)),
                ("height_px", models.PositiveIntegerField(default=0)),
                ("consent_at", models.DateTimeField()),
                ("consent_version", models.CharField(max_length=32)),
                ("crop_x", models.FloatField(blank=True, null=True)),
                ("crop_y", models.FloatField(blank=True, null=True)),
                ("crop_width", models.FloatField(blank=True, null=True)),
                ("crop_height", models.FloatField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                              related_name="profile_photo", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name="accountprofilephoto",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(crop_x__isnull=True, crop_y__isnull=True, crop_width__isnull=True, crop_height__isnull=True)
                    | models.Q(crop_x__isnull=False, crop_y__isnull=False, crop_width__isnull=False,
                               crop_height__isnull=False, crop_x__gte=0, crop_y__gte=0, crop_width__gt=0,
                               crop_height__gt=0, crop_x__lte=1, crop_y__lte=1, crop_width__lte=1, crop_height__lte=1)
                ),
                name="account_profile_photo_crop_all_or_nothing",
            ),
        ),
    ]
