"""Retain the reported intent even when a credential digest resolves to no member.

Legacy rows have no complete original payload; their keys fail closed with a conflict.
Device logs are already omitted from portable exports and tenant dumps.
"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("devices", "0013_adapter_log_append_only")]
    operations = [migrations.AddField(
        model_name="adapteraccesslog", name="intent_sha256",
        field=models.CharField(max_length=64, blank=True, default="", editable=False),
    )]
