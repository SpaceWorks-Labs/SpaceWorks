"""One mail before the last complete backup, or outside copy of one, ends (decision 2467).

While every later one lacks files it is kept for ``LAST_COMPLETE_DAYS`` beyond its expiry. The operator hears of
the end ``NOTICE_DAYS`` before it, once per backup and per copy: the audit entry of a mail that went out is the mark.
"""
from datetime import timedelta

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext, ngettext

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.backup.lost_files import files_missing
from apps.backup.models import BackupArchive
from apps.backup.offsite_retention import last_complete_copies, newer_copies_of
from apps.backup.operator_notice import archive_link, console_url, notify_superadmins
from apps.backup.retention import LAST_COMPLETE_DAYS, last_complete_archives, last_complete_until, replacements
from apps.makerspaces.models import Makerspace

NOTICE_DAYS = 14
_ACTION = "backup.operator_notice_sent"
_NOTICE = "last_complete_ending"


def notify_ending(now=None):
    """Mail about each one whose last ``NOTICE_DAYS`` have begun. Answers how many were announced."""
    now = now or timezone.now()
    told = 0
    for archive in _ending(last_complete_archives(), now).select_related("makerspace"):
        later = replacements(archive, last_complete_until(archive.expires_at)).order_by("-completed_at", "-pk").first()
        if later is not None and not _told(archive):
            told += _tell(archive, files_missing(later.manifest), space=archive.makerspace, link=archive_link(archive))
    for copy in _ending(last_complete_copies(), now).select_related("destination"):
        later = newer_copies_of(copy).order_by("-archive_completed_at_snapshot", "-pk").first()
        if later is not None and not _told(copy):
            told += _tell(copy, later.files_missing_snapshot, destination=copy.destination.name,
                          space=Makerspace.objects.filter(pk=copy.makerspace_id_snapshot).first(),
                          link=console_url("/admin/platform-data?section=offsite"))
    return told


def _ending(rows, now):
    """Those whose end is ahead, but no further than ``NOTICE_DAYS``."""
    kept = timedelta(days=LAST_COMPLETE_DAYS)
    return rows.filter(expires_at__gt=now - kept, expires_at__lte=now - kept + timedelta(days=NOTICE_DAYS)).order_by("pk")


def _told(row):
    return AuditLog.objects.filter(action=_ACTION, target_type=row._meta.label_lower, target_id=str(row.pk),
                                   meta__notice=_NOTICE).exists()


def _tell(row, missing, *, space, link, destination=""):
    from apps.operations.operator_alerts import recipients
    from config.locale_resolution import override_for
    end = timezone.localtime(last_complete_until(row.expires_at), timezone.get_default_timezone())
    sent = 0
    for user in recipients():
        with override_for(user=user):
            where = space.name if space else gettext("the whole server")
            day = date_format(end, "DATE_FORMAT")
            first = (gettext("The last complete outside copy of {where} at {destination} ends on {date}.")
                     if destination else gettext("The last complete backup of {where} ends on {date}."))
            text = "\n\n".join((
                first.format(where=where, destination=destination, date=day) + " " + ngettext(
                    "Later ones lack {count} file.", "Later ones lack {count} files.", missing).format(count=missing),
                gettext("If you still need files that only this backup holds, restore or download it before that day. "
                        "After that it is deleted, so that data people had erased does not stay in a backup for good."),
                gettext("Open the backups: {url}").format(url=link),
                gettext("You get this mail once for this backup.")))
            sent += notify_superadmins(gettext("The last complete backup ends on {date}").format(date=day), text,
                                       event="backup_last_complete_ending", emails=[user.email])
    if not sent:
        return 0  # nobody has it: the next daily run tries again
    audit.record(None, "backup.operator_notice_sent", makerspace=space, target=row,
                 meta={"notice": _NOTICE, "files_missing": missing, "recipients": sent})
    return 1
