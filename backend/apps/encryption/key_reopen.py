"""Putting retired key versions back in use, for a restore that brings back values under them."""

from dataclasses import dataclass, field

from .crypto import PiiUnavailable, decrypt
from .models import MakerspaceEncryptionKey
from .services import _audit, broker_for_backend

Status = MakerspaceEncryptionKey.Status


@dataclass
class ArchivedKeys:
    """Key versions a backup's values name, sorted by whether this server can open those values."""

    usable: set = field(default_factory=set)
    locked: set = field(default_factory=set)  # the key row is here, but its wrapping does not open
    foreign: set = field(default_factory=set)  # no key row, or another key under the same number


def check_archived_values(makerspace_id, values):
    """Open every archived value with the live key of the version it names (decision 2281).

    ``values`` are ``(version, table, pk, field, envelope)``. A version number alone proves nothing:
    after an older full restore the same number can belong to another key. Each version is unwrapped
    once, and a version that already failed is not tried again. Nothing opened here is kept.
    """
    rows = {row.version: row for row in MakerspaceEncryptionKey.objects.filter(makerspace_id=makerspace_id)}
    result, deks = ArchivedKeys(), {}
    for version, table, pk, name, envelope in values:
        if version in result.locked or version in result.foreign:
            continue
        if version not in rows:
            result.foreign.add(version)
            continue
        if version not in deks:
            deks[version] = _dek(rows[version])
        if deks[version] is None:
            result.locked.add(version)
            continue
        try:
            decrypt(envelope, deks[version], makerspace_id=makerspace_id, table=table, pk=pk, field=name)
        except PiiUnavailable:
            result.foreign.add(version)
            result.usable.discard(version)
        else:
            result.usable.add(version)
    return result


def _dek(row):
    try:
        return broker_for_backend(row.broker_backend).unwrap_dek(row.wrapped_dek, row.makerspace_id, row.version)
    except Exception:  # a broker error text could name key material, so none of it is kept
        return None


def reopen_versions(makerspace, versions):
    """Set the disabled ones back to rotated: readable, never used for writing. Returns them.

    The caller holds the makerspace row lock in its own transaction. The next key rotation moves
    the values off these versions and retires them again.

    Every version is locked, not only the disabled ones. A restore works from a snapshot taken before
    it had the space lock, so a key retired in between still looks usable there. PostgreSQL refuses to
    lock a row that changed after the snapshot, and the restore then ends with nothing changed. The
    order is the one every key change uses: the space first, then its key rows by version.
    """
    rows = MakerspaceEncryptionKey.objects.select_for_update().filter(
        makerspace_id=makerspace.pk, version__in=versions).order_by("version")
    reopened = []
    for row in rows:
        if row.status != Status.DISABLED:
            continue
        row.status, row.disabled_at = Status.ROTATED, None
        row.save(update_fields=["status", "disabled_at"])
        reopened.append(row.version)
    if reopened:
        _audit("encryption.dek_reopened", makerspace, reopened)
    return reopened
