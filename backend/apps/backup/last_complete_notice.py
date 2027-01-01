"""One mail before the last complete backup, or outside copy of one, ends (decision 2467).

While every later one lacks files it is kept for ``LAST_COMPLETE_DAYS`` beyond its expiry. The operator hears of
the end at least ``NOTICE_DAYS`` before it: ``retention`` counts those days from the activity entry written here,
and nothing ends without one. The entry is written also when no mail got through, so nothing is kept for good;
it then says 0 recipients, and the mail is tried again on each daily run until the end.
"""
from datetime import timedelta

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext, ngettext

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.backup.lost_files import files_missing
from apps.backup.offsite_retention import last_complete_copies, newer_copies_of
from apps.backup.operator_notice import archive_link, console_url, notify_superadmins
from apps.backup.retention import (
    LAST_COMPLETE_DAYS, LAST_COMPLETE_NOTICE, NOTICE_ACTION, NOTICE_DAYS, extra_days_over, last_complete_archives,
    last_complete_until, newer_good,
)
from apps.makerspaces.models import Makerspace
from apps.operations.sweep_isolation import note_failure

LEAD = timedelta(days=NOTICE_DAYS + 1)  # the check runs once a day, so the full warning fits before the end


def notify_ending(now=None):
    """Mail about each one whose end is near or already past. Answers how many were announced."""
    now = now or timezone.now()
    told = 0
    for archive in _ending(last_complete_archives(), now).select_related("makerspace"):
        later = newer_good(archive).first()
        if later:
            told += _announce(archive, now, files_missing(later.manifest), space=archive.makerspace,
                              link=archive_link(archive))
    for copy in _ending(last_complete_copies(), now).select_related("destination"):
        later = newer_copies_of(copy).order_by("-archive_completed_at_snapshot", "-pk").first()
        if later:
            told += _announce(copy, now, later.files_missing_snapshot, destination=copy.destination.name,
                              space=Makerspace.objects.filter(pk=copy.makerspace_id_snapshot).first(),
                              link=console_url("/admin/platform-data?section=offsite"))
    return told


def _ending(rows, now):
    due = rows.filter(expires_at__lte=now - timedelta(days=LAST_COMPLETE_DAYS) + LEAD)
    return due.exclude(pk__in=extra_days_over(rows, now)).order_by("pk")


def _announce(row, now, missing, *, space, link, destination=""):
    """1 when a mail went out now. The first try is recorded whatever happens: the warning counts from it."""
    entries = AuditLog.objects.filter(action=NOTICE_ACTION, target_type=row._meta.label_lower, target_id=str(row.pk),
                                      meta__notice=LAST_COMPLETE_NOTICE)
    if entries.exclude(meta__recipients=0).exists():
        return 0
    sent = 0
    try:
        sent = _mail(row, now, missing, space=space, link=link, destination=destination)
    except Exception as exc:  # one broken mail neither stops the others nor keeps this one for good
        note_failure("backup.last_complete_notice", exc)
    if sent or not entries.exists():
        audit.record(None, "backup.operator_notice_sent", makerspace=space, target=row,
                     meta={"notice": LAST_COMPLETE_NOTICE, "files_missing": missing, "recipients": sent})
    return int(bool(sent))


def _mail(row, now, missing, *, space, link, destination):
    from apps.operations.operator_alerts import recipients
    from config.locale_resolution import override_for
    end = timezone.localtime(last_complete_until(row, now), timezone.get_default_timezone())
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
    return sent
