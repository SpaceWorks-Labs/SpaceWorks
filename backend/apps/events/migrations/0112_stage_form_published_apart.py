"""B03 r3 F2: keep what a stage form has published apart from the draft staff are editing."""
from django.db import migrations, models

from apps.events.stage_publication_upgrade import backfill_published_revisions


class Migration(migrations.Migration):
    dependencies = [("events", "0111_registration_quoted_currency")]

    operations = [
        migrations.AddField(model_name="eventstageform", name="draft_settings",
                            field=models.JSONField(null=True)),
        migrations.AddField(model_name="eventstageform", name="published_revision_number",
                            field=models.PositiveIntegerField(null=True)),
        migrations.RunPython(backfill_published_revisions, migrations.RunPython.noop),
    ]
