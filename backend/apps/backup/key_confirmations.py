"""The /control/ keys page's irreversible steps: what each loses, and the typed confirmation (2465)."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from .models import BackupArchive
from .platform_key_rotation import Kind, archive_fingerprints, current_fingerprint

PURGE_WORD = "purge"


def depending_on_retiring_key(kind):
    """How many available backups are still encrypted to a key that recording a rotation would retire."""
    current = {current_fingerprint(Kind(kind))}
    rows = BackupArchive.objects.filter(status=BackupArchive.Status.AVAILABLE)
    return sum(bool(archive_fingerprints(row)[Kind(kind)] - current) for row in rows.iterator())


def is_last_backup(row):
    """Whether no other available backup covers what this one covers."""
    return not BackupArchive.objects.filter(
        status=BackupArchive.Status.AVAILABLE, scope=row.scope, makerspace_id=row.makerspace_id,
    ).exclude(pk=row.pk).exists()


def require_rotation_confirmed(kind, typed):
    if typed.strip() != str(kind):
        raise ValidationError(gettext("Type %(word)s to record this rotation. Nothing was changed.") % {"word": kind})


def require_purge_confirmed(row, typed, last_accepted):
    if typed.strip() != PURGE_WORD:
        raise ValidationError(gettext("Type %(word)s to delete this backup. Nothing was changed.") % {"word": PURGE_WORD})
    if not last_accepted and is_last_backup(row):
        raise ValidationError(gettext(
            "This is the only backup left of its kind. Tick the box to delete it anyway. Nothing was changed."))
