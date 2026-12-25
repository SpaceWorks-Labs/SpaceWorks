"""As decision 2059 did for staff cards: member-card revoke reasons are a closed set; older free text becomes "other".

Staff's own words are not lost: they move to `revoked_note`, which is stored the way the model stores it (encrypted when
personal data is encrypted). Audit rows keep the text they were written with (append-only); going back finds it there.
"""
from django.conf import settings
from django.db import migrations, models

REASONS = ("left", "lost", "stolen", "damaged", "renewed", "revoked", "other", "membership_revoked")
LIMIT = 500  # of `revoked_note` in the personal-data registry


def _cards(apps, schema_editor):
    # A plain queryset: the model's own manager refuses to write a mapped column.
    return models.QuerySet(apps.get_model("makerspaces", "MemberCard"), using=schema_editor.connection.alias)


def opened(table, pk, makerspace_id, stored):
    from apps.encryption.crypto import decrypt_with_key_loader, is_envelope
    from apps.encryption.services import get_dek
    if not is_envelope(stored):
        return stored
    return decrypt_with_key_loader(stored, makerspace_id=makerspace_id, table=table, pk=pk, field="revoked_note",
                                   load_dek=lambda version: get_dek(makerspace_id, version)).decode("utf-8")


def sealed(table, pk, makerspace_id, text):
    from apps.encryption.crypto import encrypt
    from apps.encryption.services import get_or_create_active_dek
    if not text or not settings.PII_ENCRYPTION_ENABLED:
        return text
    active = get_or_create_active_dek(makerspace_id)
    return encrypt(text.encode("utf-8"), active.dek, key_version=active.key.version, makerspace_id=makerspace_id,
                   table=table, pk=pk, field="revoked_note")


def joined(note, words):
    """The existing note, then the old words. When both do not fit, the note is cut, not the words."""
    return f"{note[:LIMIT - len(words) - 1]}\n{words}" if note else words


def without(note, words):
    """The note as it was before `joined`, or None when these words are not at its end."""
    if note == words:
        return ""
    return note[:-len(words) - 1] if note.endswith(f"\n{words}") else None


def close_reasons(apps, schema_editor):
    cards = _cards(apps, schema_editor)
    table = cards.model._meta.db_table
    rows = cards.exclude(revoked_reason="").exclude(revoked_reason__in=REASONS)
    for pk, space, words, stored in list(rows.values_list("pk", "makerspace_id", "revoked_reason", "revoked_note")):
        note = joined(opened(table, pk, space, stored), words)
        cards.filter(pk=pk).update(revoked_reason="other", revoked_note=sealed(table, pk, space, note))


def restore_reasons(apps, schema_editor):
    """Only a card whose old words are still in its audit row and at the end of its note gets them back."""
    cards = _cards(apps, schema_editor)
    table = cards.model._meta.db_table
    logs = models.QuerySet(apps.get_model("audit", "AuditLog"), using=schema_editor.connection.alias)
    rows = cards.filter(revoked_reason="other").exclude(revoked_note="")
    for pk, space, stored in list(rows.values_list("pk", "makerspace_id", "revoked_note")):
        meta = logs.filter(action="member_card.revoked", target_id=str(pk)).order_by("-pk").values_list("meta", flat=True).first()
        words = str((meta or {}).get("reason") or "")
        if not words or words in REASONS:
            continue
        note = without(opened(table, pk, space, stored), words)
        if note is not None:
            cards.filter(pk=pk).update(revoked_reason=words[:32], revoked_note=sealed(table, pk, space, note))


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0020_encrypt_wallet_push_tokens"),
                    ("makerspaces", "0175_storage_reservation_proven_address"),
                    ("audit", "0009_audit_verification_runs"),
                    ("encryption", "0012_key_rotation_state")]
    operations = [migrations.RunPython(close_reasons, reverse_code=restore_reasons)]
