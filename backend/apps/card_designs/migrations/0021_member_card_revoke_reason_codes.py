"""As decision 2059 did for staff cards: member-card revoke reasons are a closed set; older free text becomes "other".

Only `MemberCard.revoked_reason` changes. Audit rows keep the text they were written with (append-only).
"""
from django.db import migrations

REASONS = ("left", "lost", "stolen", "damaged", "renewed", "revoked", "other", "membership_revoked")


def close_reasons(apps, schema_editor):
    cards = apps.get_model("makerspaces", "MemberCard").objects.using(schema_editor.connection.alias)
    cards.exclude(revoked_reason="").exclude(revoked_reason__in=REASONS).update(revoked_reason="other")


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0020_encrypt_wallet_push_tokens"),
                    ("makerspaces", "0175_storage_reservation_proven_address")]
    operations = [migrations.RunPython(close_reasons, reverse_code=migrations.RunPython.noop)]
