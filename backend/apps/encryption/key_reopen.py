"""Putting retired key versions back in use, for a restore that brings back values under them."""

from .models import MakerspaceEncryptionKey
from .services import _audit, broker_for_backend

Status = MakerspaceEncryptionKey.Status


def unusable_versions(makerspace_id, versions):
    """The given versions that cannot open a value here: no key row, or a wrapping nobody can open.

    A disabled version is fine. The opened key is dropped at once and never cached.
    """
    rows = {row.version: row for row in MakerspaceEncryptionKey.objects.filter(
        makerspace_id=makerspace_id, version__in=versions)}
    return sorted(version for version in versions if version not in rows or not _opens(rows[version]))


def _opens(row):
    try:
        broker_for_backend(row.broker_backend).unwrap_dek(row.wrapped_dek, row.makerspace_id, row.version)
    except Exception:  # a broker error text could name key material, so none of it is kept
        return False
    return True


def reopen_versions(makerspace, versions):
    """Set the disabled ones back to rotated: readable, never used for writing. Returns them.

    The caller holds the makerspace row lock in its own transaction. The next key rotation moves
    the values off these versions and retires them again.
    """
    rows = MakerspaceEncryptionKey.objects.select_for_update().filter(
        makerspace_id=makerspace.pk, version__in=versions, status=Status.DISABLED).order_by("version")
    reopened = []
    for row in rows:
        row.status, row.disabled_at = Status.ROTATED, None
        row.save(update_fields=["status", "disabled_at"])
        reopened.append(row.version)
    if reopened:
        _audit("encryption.dek_reopened", makerspace, reopened)
    return reopened
