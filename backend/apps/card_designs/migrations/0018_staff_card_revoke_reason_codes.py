"""Decision 2059: staff-card revoke reasons are a closed set; older free text becomes "other".

Only `StaffCard.revoked_reason` changes. Audit rows keep the text they were written with (append-only).
"""
from django.db import migrations

REASONS = ("left", "lost", "stolen", "damaged", "revoked", "other",
           "staff_access_ended", "roles_changed", "access_revocation_retry", "account_restricted")


def close_reasons(apps, schema_editor):
    cards = apps.get_model("card_designs", "StaffCard").objects.using(schema_editor.connection.alias)
    cards.exclude(revoked_reason="").exclude(revoked_reason__in=REASONS).update(revoked_reason="other")


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0017_card_reconciliation_and_cleanup")]
    operations = [migrations.RunPython(close_reasons, reverse_code=migrations.RunPython.noop)]
