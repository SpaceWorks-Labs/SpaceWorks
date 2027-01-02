"""Marks an open upload of a person without an account (aud-security-3-r2 F1, decision 2278)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("makerspaces", "0174_makerspace_accessibility_notes"),
    ]

    operations = [
        migrations.AddField(
            model_name="storagequotareservation",
            name="proven_address",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
