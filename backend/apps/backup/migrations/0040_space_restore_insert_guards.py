"""Let a one-space restore put back rows of closed rounds, reported jobs and expired files.

Seven BEFORE INSERT guards judge a new row by today's state, so a restore of any space
that had used those features always failed. They now also accept a row of the exact
makerspace named by the transaction-local ``app.space_restore_makerspace_id`` setting,
which only ``apps.backup.space_restore_guards`` sets.
"""

from django.db import migrations

from ._space_restore_insert_guards import FORWARD, REVERSE


class Migration(migrations.Migration):
    dependencies = [
        ("backup", "0039_plain_admin_names"),
        ("events", "0106_checkin_intent_sha256"),
        ("devices", "0017_adapter_credential_live_digest"),
    ]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
