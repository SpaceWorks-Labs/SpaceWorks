"""Decision 2234: a request wiped before this release also loses its space name, address and location."""
from django.db import migrations


def wipe(apps, schema_editor):
    rows = apps.get_model("hosting_requests", "HostingRequest").objects.using(schema_editor.connection.alias)
    rows.filter(redacted_at__isnull=False).update(space_name="", proposed_slug="", location="")


class Migration(migrations.Migration):
    dependencies = [("hosting_requests", "0004_requested_kind")]

    # The wiped text is gone for good, so there is nothing to put back.
    operations = [migrations.RunPython(wipe, migrations.RunPython.noop)]
