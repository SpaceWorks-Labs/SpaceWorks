"""What a refused request is told while the whole deployment stands still."""

from datetime import timedelta

from django.conf import settings
from django.db import OperationalError, ProgrammingError
from django.utils import timezone
from django.utils.translation import gettext, ngettext


def minutes_left(ends_at):
    """Whole minutes until the copy can start, plus one for the copy itself; never less than one."""
    seconds = max(0, (ends_at - timezone.now()).total_seconds())
    return int(-(-seconds // 60)) + 1


def quiesced():
    """``(detail, seconds to wait or None)``: a backup names itself and its end, a restore stays a restore."""
    from apps.backup.models import DeploymentRecoveryState

    try:
        row = DeploymentRecoveryState.objects.filter(pk=1).values("active_restore_id", "updated_at").first()
    except (OperationalError, ProgrammingError):
        row = None
    if row is None or row["active_restore_id"]:
        return gettext("This deployment is temporarily unavailable for restore."), None
    minutes = minutes_left(row["updated_at"] + timedelta(seconds=settings.BACKUP_PRESIGN_DRAIN_SECONDS))
    return ngettext(
        "A backup of this server is being made. Try again in about %(minutes)s minute.",
        "A backup of this server is being made. Try again in about %(minutes)s minutes.", minutes,
    ) % {"minutes": minutes}, minutes * 60
