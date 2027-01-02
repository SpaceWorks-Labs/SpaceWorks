"""Platform-email notices to the superadmins (release 2 L11; #128 C-24).

* "Archive ready" is OPTIONAL and off by default (``archive_ready_notice_enabled``). It
  is sent for a whole-platform archive and for an on-demand "Back up now" archive, never
  for nightly one-space, safety or extracted restore points. It carries a link that only
  opens a page for a signed-in superadmin: never the file, never an attachment, never a
  download bearer. Spaces get no backup email.
* A failed restore drill and a new self-host move request always notify.
* A backup made without files the storage had lost (decision 2459) notifies once, and again only when
  a later backup of the same scope lacks more files than the one before it. ``last_complete_notice`` tells
  before the last complete one ends.

Platform mail goes through the platform connection on the governance stream; a delivery
failure is logged and swallowed, never raised into the backup, drill or request flow.
"""
import logging
import time

from django.core import signing
from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext, ngettext

from apps.audit import services as audit
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
SALT = "backup.archive_ready_notice"
LINK_MAX_AGE = 7 * 24 * 3600
TAKEN = frozenset({"sent", "delivered"})


def superadmin_emails():
    from apps.accounts.models import User
    return [email.strip() for email in User.objects.filter(
        is_active=True, is_superuser=True, access_status=User.AccessStatus.ACTIVE,
    ).exclude(email="").values_list("email", flat=True) if email.strip()]


def notify_superadmins(subject, text, *, event, wait=0, emails=None, queued=False, **source):
    """Mail each superadmin, or only ``emails``; count only what a mail server took.

    ``wait`` gives a worker that many seconds. ``queued`` keeps the text with the mail, so the outbox sends it again
    after a failure (not with encrypted platform mail, which is never stored).
    """
    from apps.integrations.dispatch import dispatch_email
    logs = []
    for email in superadmin_emails() if emails is None else emails:
        try:
            logs.append(dispatch_email(to_email=email, subject=subject, text_body=text, makerspace=None,
                           connection="platform", stream="governance", event=event, audience="superadmin",
                           persist_body=queued, sync=not queued, **source))
        except Exception as exc:  # no exception text: provider errors can carry addresses
            note_failure("backup.notify_superadmins", exc)
            logger.warning(f"{event}_failed")
    until = time.monotonic() + wait
    while any(_waiting(log) for log in logs) and time.monotonic() < until:
        time.sleep(1)
        for log in filter(_waiting, logs):
            log.refresh_from_db(fields=["status"])
    return sum(getattr(log, "status", "") in TAKEN for log in logs)


def _waiting(log):
    return getattr(log, "status", "") in ("pending", "sending")


def _base_url():
    from django.conf import settings
    return (getattr(settings, "PUBLIC_APP_BASE_URL", "") or "").rstrip("/")


def console_url(path):
    return _base_url() + path


def _console_link(section):
    """The web console's page when /control/ is closed, which is how a server is installed (decision 2119)."""
    from django.conf import settings
    return "" if settings.CONTROL_PLANE_PROXY else console_url(f"/admin/platform-data?section={section}")


def archive_link(archive):
    if link := _console_link("backups"):
        return link
    token = signing.dumps({"archive": str(archive.pk)}, salt=SALT)
    return _base_url() + reverse("admin:backup_backuparchive_notice", args=[token])


def archive_from_token(token):
    try:
        return signing.loads(token, salt=SALT, max_age=LINK_MAX_AGE)["archive"]
    except (signing.BadSignature, KeyError, TypeError):
        return None


def notify_archive_ready(archive):
    try:
        return _archive_ready(archive)
    except Exception:  # an optional notice never fails the backup that triggered it
        logger.warning("backup_archive_ready_notice_failed")
        return 0


def _archive_ready(archive):
    from .models import BackupArchive, PlatformBackupSettings
    if not PlatformBackupSettings.load().archive_ready_notice_enabled:
        return 0
    if archive.status != BackupArchive.Status.AVAILABLE or not (
            archive.scope == BackupArchive.Scope.DEPLOYMENT or archive.trigger == BackupArchive.Trigger.ON_DEMAND):
        return 0
    where = archive.makerspace.name if archive.makerspace_id else "the whole platform"
    text = (f"A backup of {where} is ready. It is encrypted to the platform key and stays on the server.\n\n"
            f"Open it here (you will be asked to sign in): {archive_link(archive)}\n\n"
            "This link opens a page only; it never downloads the file.")
    sent = notify_superadmins("Backup archive ready", text, event="backup_archive_ready")
    audit.record(None, "backup.operator_notice_sent", makerspace=archive.makerspace, target=archive,
                 meta={"notice": "archive_ready", "scope": archive.scope, "recipients": sent})
    return sent


def notify_files_missing(archive):
    """After the commit that makes ``archive`` available; the mail itself never undoes the backup."""
    from .lost_files import files_missing
    missing = files_missing(archive.manifest)
    if missing and archive.trigger != "extracted" and missing > files_missing(_manifest_before(archive)):
        transaction.on_commit(lambda: _mail_files_missing(archive, missing), robust=True)


def bucket_emptied(manifest):
    """True when every file of a bucket is gone that the backup before still held (decision 2460)."""
    return bool((manifest or {}).get("storage", {}).get("all_gone_buckets"))


def wrong_bucket_hint():
    return gettext("All files of one storage bucket are gone that the previous backup still held. The likely cause is "
                   "a wrong bucket name in the storage settings (AWS_STORAGE_BUCKET_NAME or PUBLIC_IMAGE_BUCKET).")


def _manifest_before(archive):
    """The previous good backup of the same scope and space; one extracted today holds old data, so it does not count."""
    from .models import BackupArchive
    return BackupArchive.objects.filter(
        scope=archive.scope, makerspace_id=archive.makerspace_id, completed_at__lte=archive.completed_at,
        status__in=(BackupArchive.Status.AVAILABLE, BackupArchive.Status.EXPIRED),
    ).exclude(pk=archive.pk).exclude(trigger="extracted").order_by("-completed_at", "-pk").values_list(
        "manifest", flat=True).first()


def _mail_files_missing(archive, missing):
    from apps.operations.operator_alerts import recipients
    from config.locale_resolution import override_for
    from .retention import LAST_COMPLETE_DAYS
    sent = 0
    for user in recipients():
        with override_for(user=user):
            where = archive.makerspace.name if archive.makerspace_id else gettext("the whole server")
            subject = ngettext("Backup complete, {count} file missing", "Backup complete, {count} files missing",
                               missing).format(count=missing)
            text = "\n\n".join((
                gettext("A new backup is complete ({where}), but some files are no longer in the file storage, "
                        "so the backup does not hold them: {count}.").format(where=where, count=missing),
                *([wrong_bucket_hint()] if bucket_emptied(archive.manifest) else []),
                gettext("Everything else is in the backup. An older backup may still hold these files. "
                        "The newest backup without missing files is kept for at most {days} days beyond its normal end.").format(days=LAST_COMPLETE_DAYS),
                gettext("Open the backups: {url}").format(url=archive_link(archive)),
                gettext("You get this mail again only when a later backup lacks more files.")))
            sent += notify_superadmins(subject, text, event="backup_files_missing", emails=[user.email])
    audit.record(None, "backup.operator_notice_sent", makerspace=archive.makerspace, target=archive,
                 meta={"notice": "files_missing", "scope": archive.scope, "recipients": sent})


def notify_drill_failed(report):
    link = _console_link("restore-drills") or (
        _base_url() + reverse("admin:backup_restoredrillreport_change", args=[report.pk]))
    text = (f"A scheduled restore drill failed ({report.error_code}). The live server was not touched.\n\n"
            f"Review the drill report: {link}")
    transaction.on_commit(lambda: notify_superadmins("Restore drill failed", text, event="backup_drill_failed"))
