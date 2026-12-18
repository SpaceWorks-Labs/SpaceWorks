"""Bind guest-pass operation receipts to the original issuing intent."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("makerspaces", "0156_fundraising_role_550")]
    operations = [migrations.AddField(
        model_name="guestpass", name="issuing_intent",
        field=models.JSONField(default=dict, editable=False),
    )]
