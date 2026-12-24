"""The reminder to copy the key files off the server (decision 2248).

A backup that nobody can open is no backup, so the staff console reminds the superadmins until
one of them confirms the copy. The confirmation remembers which public keys it was about: after
a key change the reminder comes back. Only fingerprints of public keys are stored, never a key.
"""
from django.conf import settings
from django.utils import timezone

from apps.audit import services as audit

from .platform_key_rotation import Kind, current_fingerprint

# Where the installer keeps the private halves, inside SPACEWORKS_OPS_HOST_DIR on the server.
HOST_FILES = {Kind.PLATFORM: "work/age-identity.txt", Kind.SERVER: "restore-key/identity.txt"}


def current_keys():
    found = {kind.value: current_fingerprint(kind) for kind in (Kind.PLATFORM, Kind.SERVER)}
    return {kind: value for kind, value in found.items() if value}


def key_copy_due(row):
    confirmed = row.key_copy_confirmed_keys or {}
    return any(confirmed.get(kind) != value for kind, value in current_keys().items())


def key_copies():
    """The keys this server uses and, on an install made by the installer, the file to copy."""
    managed = settings.SPACEWORKS_DEPLOYMENT_MODE == "managed"
    folder = settings.SPACEWORKS_OPS_HOST_DIR
    return [{"kind": kind, "file": "" if managed else f"{folder}/{HOST_FILES[kind]}"} for kind in current_keys()]


def confirm_key_copy(actor, row):
    """Remember who said the current keys are copied. Call inside a transaction with the row locked."""
    if not key_copy_due(row):
        return
    row.key_copy_confirmed_keys = current_keys()
    row.key_copy_confirmed_at = timezone.now()
    row.save(update_fields=("key_copy_confirmed_keys", "key_copy_confirmed_at", "updated_at"))
    audit.record(actor, "backup.key_copy_confirmed", target=row, meta={"keys": sorted(row.key_copy_confirmed_keys)})
