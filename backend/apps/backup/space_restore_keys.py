"""The encryption key versions a one-space archive needs (decision 2245).

An archive holds values as stored, sealed under the space's own keys, and a rotation since then
may have retired some of those keys. Which versions are needed is decided in one place,
``encryption.key_references``; this module only applies the answer to a restore.
"""

from django.utils.translation import gettext

from .space_restore_plan import SpaceRestoreError


def required_versions(makerspace, archive):
    """Key versions the archive's values name; refuses when one of them cannot be opened."""
    from apps.encryption.key_references import backup_labels, versions_named_in
    from apps.encryption.key_reopen import unusable_versions

    versions = set()
    for label in backup_labels():
        versions |= versions_named_in(label, archive.rows(label))
    missing = unusable_versions(makerspace.pk, versions)
    if missing:
        raise SpaceRestoreError("archive_key_unavailable", gettext(
            "This backup holds values under encryption key version %(versions)s of this space, and this server "
            "cannot open that key. If the master key was changed since the backup, set the earlier one as "
            "PII_MASTER_KEY_PREVIOUS and try again."
        ) % {"versions": ", ".join(map(str, missing))})
    return versions


def reopen_archive_keys(makerspace, archive):
    """Inside the restore's transaction, before any row goes in: every value it brings back is readable."""
    from apps.encryption.key_reopen import reopen_versions

    return reopen_versions(makerspace, required_versions(makerspace, archive))
