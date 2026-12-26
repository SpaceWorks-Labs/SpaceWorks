"""Plain personal data in a one-space backup, sealed while it returns to a server that encrypts now.

A backup made before encryption was switched on, or while it was off for a time, holds that text as it
was typed. Written back like that, it would stay readable in the database of a server that promises
encryption. So a restore seals it as a fresh save would, before the row goes in: some restored rows can
never be changed later. The other direction, sealed values on a server that does not encrypt now, is
refused by ``space_restore_keys`` before anything is written.
"""

from django.conf import settings

from apps.encryption import look_alikes, services
from apps.encryption.crypto import encrypt, is_envelope
from apps.encryption.registry import fields_for_label

REGISTRATION = "events.EventRegistration"


class RowSealer:
    def __init__(self, makerspace_id, archive):
        from .space_restore_keys import archived_history

        self.makerspace_id = makerspace_id
        self.enabled = settings.PII_ENCRYPTION_ENABLED
        self._backup, self._live, self._active = archived_history(archive), None, None

    def seal(self, model, record, archived):
        """``record`` with its plain values sealed.

        ``archived`` are the fields as the backup holds them, or None for a live row that is put back. A
        value that differs from them is a live one that stays (somebody's withdrawal, for example), and
        only the live key history knows if that one is sealed already.
        """
        label, changed = model._meta.label, {}
        if not self.enabled:
            return record
        for field in fields_for_label(label):
            name = field.field_name
            raw = record["fields"].get(name)
            if raw in ("", None) or not look_alikes.can_be_typed(field):
                continue
            from_backup = archived is not None and archived.get(name) == raw
            if is_envelope(raw) and not self._history(from_backup).never_sealed(field, raw):
                continue
            changed[name] = self._sealed(model, record["pk"], name, raw)
            if label == REGISTRATION and name == "email":
                changed.update(self._email_hash(record, raw))
        return {**record, "fields": {**record["fields"], **changed}} if changed else record

    def _history(self, from_backup):
        if from_backup:
            return self._backup
        if self._live is None:
            self._live = look_alikes.key_history(self.makerspace_id)
        return self._live

    def _sealed(self, model, pk, name, raw):
        if self._active is None:
            self._active = services.get_or_create_active_dek(self.makerspace_id)
        return encrypt(raw.encode("utf-8"), self._active.dek, key_version=self._active.key.version,
                       makerspace_id=self.makerspace_id, table=model._meta.db_table,
                       pk=model._meta.pk.to_python(pk), field=name)

    def _email_hash(self, record, email):
        """A sealed address is found again by this hash only (the "already registered" check)."""
        from apps.tenant_migration.event_hashes import event_registration_hash_columns

        columns = event_registration_hash_columns(
            email, target_makerspace_id=self.makerspace_id, target_event_id=int(record["fields"]["event"]))
        return {"email_exact_hash": columns["email_exact_hash"],
                "email_hash_generation": columns["email_hash_generation_id"]}


def ensure_write_key(makerspace_id):
    """Make the space's key while the space is still open: inside the closed restore nothing new may be made."""
    if settings.PII_ENCRYPTION_ENABLED:
        services.get_or_create_active_dek(makerspace_id)
