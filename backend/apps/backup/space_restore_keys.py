"""The encryption keys a one-space archive needs (decisions 2245 and 2281).

An archive holds values as stored, sealed under the space's own keys. A rotation since then may
have retired some of those keys, and an older full restore may have put another key under the same
version number. So before a restore writes anything, every value it would bring back is opened with
the live key of the version the value names. Where such values are is decided in one place,
``encryption.key_references``; this module only applies the answer to a restore.

A server whose encryption is switched off can still open such values, but it cannot search them, and
new values would stand beside them unsealed. So it refuses them, also when only some rows are sealed.
"""

from django.apps import apps
from django.conf import settings
from django.utils.translation import gettext

from .space_restore_plan import KEPT_LIVE, SpaceRestoreError
from .space_restore_skips import returning_rows


def _sealed_values(archive):
    """(label, version, model, pk, field, envelope) of every sealed value in the rows the restore inserts."""
    from apps.encryption.key_references import backup_labels, envelopes_in

    history = archived_history(archive)
    restored = {*archive.replaced_labels(), *KEPT_LIVE}
    for label in backup_labels():
        if label not in restored:
            continue
        model = apps.get_model(label)
        for version, pk, field, envelope in envelopes_in(label, returning_rows(model, archive), history):
            yield label, version, model, pk, field, envelope


def _values(archive):
    for _label, version, model, pk, field, envelope in _sealed_values(archive):
        yield version, model._meta.db_table, model._meta.pk.to_python(pk), field, envelope


def _needs_encryption(archive):
    """Some columns are sealed on every server. Any other sealed value needs encryption switched on."""
    from apps.encryption.look_alikes import can_be_typed
    from apps.encryption.registry import all_fields

    optional = {(field.model_label, field.field_name) for field in all_fields() if can_be_typed(field)}
    return any((label, field) in optional for label, _v, _m, _pk, field, _e in _sealed_values(archive))


def archived_history(archive):
    """The space's keys as the backup recorded them: what typed text is told apart with.

    Read from the backup, not from this server: a key this server lost must still refuse the restore.
    A backup without that record is held to the strict rule.
    """
    from apps.encryption.look_alikes import KeyHistory

    recorded = archive.manifest.get("encryption_keys")
    if not isinstance(recorded, dict) or not isinstance(recorded.get("versions"), list):
        return KeyHistory()
    return KeyHistory(recorded.get("encrypted") is not False, frozenset(recorded["versions"]))


def required_versions(makerspace, archive):
    """Key versions the restored values need; refuses when one of the values does not open here."""
    from apps.encryption.key_reopen import check_archived_values

    keys = check_archived_values(makerspace.pk, _values(archive))
    if keys.foreign:
        raise SpaceRestoreError("archive_key_mismatch", gettext(
            "This backup holds values under encryption key version %(versions)s of this space, and this server "
            "does not have the key they were written with. That can happen after an older backup of the whole "
            "server was restored. No master key setting can change this. Nothing was changed."
        ) % {"versions": _listed(keys.foreign)})
    if keys.locked:
        raise SpaceRestoreError("archive_key_unavailable", gettext(
            "This backup holds values under encryption key version %(versions)s of this space, and this server "
            "cannot open that key. If the master key was changed since the backup, set the earlier one as "
            "PII_MASTER_KEY_PREVIOUS and try again."
        ) % {"versions": _listed(keys.locked)})
    if not settings.PII_ENCRYPTION_ENABLED and _needs_encryption(archive):
        raise SpaceRestoreError("archive_encryption_off", gettext(
            "This backup holds encrypted personal data, and encryption is switched off on this server now. "
            "Switch it on again (PII_ENCRYPTION_ENABLED=True), restart the server and restore again. "
            "Nothing was changed."
        ))
    return keys.usable


def _listed(versions):
    return ", ".join(map(str, sorted(versions)))


def reopen_archive_keys(makerspace, archive):
    """Inside the restore's transaction, before any row goes in: every value it brings back is readable."""
    from apps.encryption.key_reopen import reopen_versions

    return reopen_versions(makerspace, required_versions(makerspace, archive))
