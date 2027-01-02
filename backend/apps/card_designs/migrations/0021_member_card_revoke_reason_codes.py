"""As decision 2059 did for staff cards: member-card revoke reasons are a closed set; older free text becomes "other".

Staff's own words are not lost: they move to `revoked_note`, which is stored the way the model stores it (encrypted when
personal data is encrypted). Audit rows keep the text they were written with (append-only); going back finds it there.

One card or one space never stops the update. Keys are read here, not through `encryption.services`: that would refuse a
closed space without a key, and would read `Makerspace` columns that later migrations add. When the words cannot be
encrypted, nothing is stored in plain text: the audit row keeps them, or, without such a row, the card stays as it is.
The migration prints how many cards that were, and `manage.py finish_card_reasons` moves the kept words later.
"""
from types import SimpleNamespace

from django.conf import settings
from django.core.exceptions import FieldError
from django.db import migrations, models, transaction

REASONS = ("left", "lost", "stolen", "damaged", "renewed", "revoked", "other", "membership_revoked")
LIMIT = 500  # of `revoked_note` in the personal-data registry


def _rows(apps, schema_editor, app, name):
    # A plain queryset: the model's own manager refuses to write a mapped column.
    return models.QuerySet(apps.get_model(app, name), using=schema_editor.connection.alias)


def _next_version(apps, schema_editor, makerspace_id, latest):
    """`encryption.key_references.next_version`, over the tables and columns that exist at this point of the update."""
    from apps.encryption.crypto import ENVELOPE_PREFIX
    from apps.encryption.key_references import named_in
    from apps.encryption.registry import fields_for_label, registered_labels
    taken = set()
    for label in registered_labels():
        for field in fields_for_label(label):
            try:
                rows = _rows(apps, schema_editor, *label.split(".")).filter(**{
                    field.makerspace_path.replace(".", "__"): makerspace_id,
                    f"{field.field_name}__startswith": ENVELOPE_PREFIX})
            except (LookupError, FieldError):
                continue  # not there yet, so it holds nothing
            taken.update(rows.order_by().values_list(named_in(field.field_name), flat=True).distinct())
    version = latest + 1
    while str(version) in taken:
        version += 1
    return version


def active_key(apps, schema_editor, makerspace_id):
    """(key, version) of a space, open or closed; a space without a key gets one."""
    from apps.audit.services import record
    from apps.encryption.services import configured_broker, unwrap_dek
    keys = _rows(apps, schema_editor, "encryption", "MakerspaceEncryptionKey").filter(makerspace_id=makerspace_id)
    key = keys.filter(status="active").first()
    if key is not None:
        return unwrap_dek(key), key.version
    latest = keys.order_by("-version").values_list("version", flat=True).first() or 0
    version = _next_version(apps, schema_editor, makerspace_id, latest)
    broker = configured_broker()
    made = broker.create_dek(makerspace_id, version)
    keys.create(makerspace_id=makerspace_id, version=version, wrapped_dek=made.wrapped_dek,
                broker_backend=broker.backend, broker_key_id=made.broker_key_id)
    record(None, "encryption.dek_created", makerspace=SimpleNamespace(pk=makerspace_id),
           meta={"makerspace_id": makerspace_id, "versions": [version]}, using=schema_editor.connection.alias)
    return made.dek, version


class Keys:
    """The keys of one run. A failure is remembered, so a key service that is down is not asked again for every card."""
    GIVE_UP = 3  # spaces in a row for which an outside key service failed; a local key fails at once and is not counted

    def __init__(self, apps, schema_editor):
        self.apps, self.schema_editor = apps, schema_editor
        self.found, self.failed, self.in_a_row = {}, set(), 0

    def _get(self, wanted, ask):
        from apps.encryption.crypto import PiiKeyUnavailable
        if wanted in self.found:
            return self.found[wanted]
        if wanted in self.failed or self.in_a_row >= self.GIVE_UP:
            raise PiiKeyUnavailable()
        try:
            # Its own savepoint, before the card's: a new key must outlive a card that fails after it.
            with transaction.atomic(using=self.schema_editor.connection.alias):
                self.found[wanted] = ask()
        except Exception as error:
            self.failed.add(wanted)
            if settings.PII_KEY_BROKER != "local" and not isinstance(error, PiiKeyUnavailable):
                self.in_a_row += 1
            raise
        self.in_a_row = 0
        return self.found[wanted]

    def active(self, makerspace_id):
        return self._get((makerspace_id, None), lambda: active_key(self.apps, self.schema_editor, makerspace_id))

    def version(self, makerspace_id, version):
        from apps.encryption.services import unwrap_dek
        rows = _rows(self.apps, self.schema_editor, "encryption", "MakerspaceEncryptionKey")
        return self._get((makerspace_id, version),
                         lambda: unwrap_dek(rows.get(makerspace_id=makerspace_id, version=version)))


def opened(keys, pk, makerspace_id, stored):
    from apps.encryption.crypto import decrypt_with_key_loader, is_envelope
    if not is_envelope(stored):
        return stored
    return decrypt_with_key_loader(stored, makerspace_id=makerspace_id, table="makerspaces_membercard", pk=pk,
                                   field="revoked_note",
                                   load_dek=lambda version: keys.version(makerspace_id, version)).decode("utf-8")


def sealed(keys, pk, makerspace_id, text):
    from apps.encryption.crypto import encrypt
    if not text or not settings.PII_ENCRYPTION_ENABLED:
        return text
    dek, version = keys.active(makerspace_id)
    return encrypt(text.encode("utf-8"), dek, key_version=version, makerspace_id=makerspace_id,
                   table="makerspaces_membercard", pk=pk, field="revoked_note")


def joined(note, words):
    """The existing note, then the old words. When both do not fit, the note is cut, not the words."""
    return f"{note[:LIMIT - len(words) - 1]}\n{words}" if note else words


def without(note, words):
    """The note as it was before `joined`, or None when these words are not at its end."""
    if note == words:
        return ""
    return note[:-len(words) - 1] if note.endswith(f"\n{words}") else None


def _audited_reason(apps, schema_editor, pk):
    logs = _rows(apps, schema_editor, "audit", "AuditLog").filter(action="member_card.revoked", target_id=str(pk))
    meta = logs.order_by("-pk").values_list("meta", flat=True).first()
    return str((meta or {}).get("reason") or "")


def close_reasons(apps, schema_editor):
    cards = _rows(apps, schema_editor, "makerspaces", "MemberCard")
    rows = cards.exclude(revoked_reason="").exclude(revoked_reason__in=REASONS)
    keys = Keys(apps, schema_editor)
    audited = kept = 0
    for pk, space, words, stored in list(rows.values_list("pk", "makerspace_id", "revoked_reason", "revoked_note")):
        try:
            note = sealed(keys, pk, space, joined(opened(keys, pk, space, stored), words))
            with transaction.atomic(using=schema_editor.connection.alias):
                cards.filter(pk=pk).update(revoked_reason="other", revoked_note=note)
        except Exception:  # a lost or closed key, or a key service that does not answer: never the whole update
            if _audited_reason(apps, schema_editor, pk) == words:
                cards.filter(pk=pk).update(revoked_reason="other")
                audited += 1
            else:
                kept += 1
    if audited:
        print(f"\n  WARNING {audited} revoked member card(s): the typed reason could not be encrypted, so it is not in the "
              "staff note. The activity log still has it.")
    if kept:
        print(f"\n  WARNING {kept} revoked member card(s) keep the typed reason as it was: it could not be encrypted, and "
              "the activity log does not have it. Run `python manage.py finish_card_reasons` when the encryption key "
              "or the key service works again.")
    return kept


def restore_reasons(apps, schema_editor):
    """Only a card whose old words are still in its audit row and at the end of its note gets them back."""
    cards = _rows(apps, schema_editor, "makerspaces", "MemberCard")
    rows = cards.filter(revoked_reason="other").exclude(revoked_note="")
    keys = Keys(apps, schema_editor)
    left = 0
    for pk, space, stored in list(rows.values_list("pk", "makerspace_id", "revoked_note")):
        words = _audited_reason(apps, schema_editor, pk)
        if not words or words in REASONS:
            continue
        try:
            note = without(opened(keys, pk, space, stored), words)
            if note is not None:
                note = sealed(keys, pk, space, note)
                with transaction.atomic(using=schema_editor.connection.alias):
                    cards.filter(pk=pk).update(revoked_reason=words[:32], revoked_note=note)
        except Exception:
            left += 1
    if left:
        print(f"\n  WARNING {left} revoked member card(s) keep the reason \"other\": the staff note could not be read.")


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0020_encrypt_wallet_push_tokens"),
                    ("makerspaces", "0175_storage_reservation_proven_address"),
                    ("audit", "0012_verification_requester_authority_choice"),
                    ("encryption", "0012_key_rotation_state")]
    operations = [migrations.RunPython(close_reasons, reverse_code=restore_reasons)]
