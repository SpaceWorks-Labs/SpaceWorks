import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """Code from before an added column must still be able to insert after a failed update goes back."""

    dependencies = [("makerspaces", "0176_guest_pass_invites")]

    operations = [
        migrations.AlterField(
            "makerspaceloanpolicy", "block_new_loans_after_overdue_days",
            models.PositiveIntegerField(db_default=0, default=0,
                                        validators=[django.core.validators.MaxValueValidator(365)])),
        migrations.AlterField(
            "makerspace", "accessibility_notes",
            models.TextField(blank=True, db_default="", default="", max_length=1000)),
        migrations.AlterField(
            "storagequotareservation", "proven_address",
            models.CharField(blank=True, db_default="", default="", max_length=64)),
    ]
