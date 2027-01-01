"""When a completed backup archive expires (BK-09: nightly backups keep 7 daily + 4 weekly).

Archives from the nightly scheduled run, and the nightly per-space archives (#111 Q4),
are rotated grandfather-father-son style:
every one is kept for `DAILY_KEEP_DAYS`, and the first one completed in each ISO week
(per scope and makerspace) is the weekly copy, kept for `WEEKLY_KEEP_WEEKS` weeks.
On-demand archives, which an operator asked for explicitly, keep the configurable
flat `PlatformBackupSettings.retention_days`.

Expiry is stamped once, at completion, so the existing `purge_expired_archives`
sweep stays the only thing that deletes archive bytes.

One rule overrides the expiry: the newest good archive of the platform, and of each
space, is never pruned (decision 2202). If backups stop working, retention must not
quietly delete the last one. Such an archive stays downloadable and restorable. A backup
with files missing (decision 2459) does not replace a complete one, so the newest complete
one stays as well, but for ``LAST_COMPLETE_DAYS`` beyond its expiry at most (decision 2467).
The operator always gets ``NOTICE_DAYS`` of warning: they count from the recorded notice, so
after a long pause without backups the last complete one ends that many days after the next run.
"""

from datetime import timedelta

from django.db import models
from django.utils import timezone

from apps.backup.lost_files import files_missing

DAILY_KEEP_DAYS = 7
WEEKLY_KEEP_WEEKS = 4
# How long the newest complete backup outlives its expiry once later ones lack files (decision 2467).
# A lost file can stay lost, and then no later backup is ever complete: without this end the old one,
# with everything people had erased since, would stay for good. Fixed on purpose: the privacy page names it.
LAST_COMPLETE_DAYS = 90
NOTICE_DAYS = 14
NOTICE_ACTION = "backup.operator_notice_sent"
LAST_COMPLETE_NOTICE = "last_complete_ending"  # the ``notice`` in the entry's meta


def _week_start(moment):
    start = moment - timedelta(days=moment.isocalendar().weekday - 1)
    return start.replace(hour=0, minute=0, second=0, microsecond=0)


def is_weekly_copy(archive, completed_at):
    """The first nightly archive of this scope/makerspace to complete in its ISO week."""
    from apps.backup.models import BackupArchive

    return not (
        BackupArchive.objects.filter(
            scope=archive.scope,
            makerspace_id=archive.makerspace_id,
            completed_at__gte=_week_start(completed_at),
            completed_at__lt=completed_at,
            status__in=(BackupArchive.Status.AVAILABLE, BackupArchive.Status.EXPIRED),
        )
        .filter(models.Q(backup_run__isnull=False) | models.Q(trigger="nightly"))
        .exclude(pk=archive.pk)
        .exists()
    )


# These never replace a real backup. One extracted from a whole-platform backup holds OLD
# data under today's date; one made before a restore holds the damage being repaired.
STAND_INS = ("extracted", "safety")
# Holds every file: only a backup made although the store had lost some carries this entry.
# ``isnull`` and not ``exclude``: most manifests have no ``storage`` at all, and NOT NULL is no match.
COMPLETE = models.Q(manifest__storage__not_captured__isnull=True)
LACKING = models.Q(manifest__storage__not_captured__isnull=False)


def _noticed_at(model, pks):
    """{id as text: when the operator was first told, or it was first tried, that this one ends}."""
    from apps.audit.models import AuditLog

    return dict(AuditLog.objects.filter(
        action=NOTICE_ACTION, meta__notice=LAST_COMPLETE_NOTICE, target_type=model._meta.label_lower,
        target_id__in=[str(pk) for pk in pks],
    ).order_by().values("target_id").annotate(at=models.Min("created_at")).values_list("target_id", "at"))


def extra_days_over(rows, now=None):
    """The ids of ``rows`` (backups or outside copies) that had their extra days and the full warning."""
    now = now or timezone.now()
    pks = list(rows.filter(expires_at__lte=now - timedelta(days=LAST_COMPLETE_DAYS)).values_list("pk", flat=True))
    noticed = _noticed_at(rows.model, pks) if pks else {}
    warned = now - timedelta(days=NOTICE_DAYS)
    return [pk for pk in pks if str(pk) in noticed and noticed[str(pk)] <= warned]


def last_complete_until(row, now=None):
    """When the newest complete backup, or outside copy of one, ends at the latest."""
    end, warning = row.expires_at + timedelta(days=LAST_COMPLETE_DAYS), timedelta(days=NOTICE_DAYS)
    noticed = _noticed_at(type(row), [row.pk]).get(str(row.pk)) or now or timezone.now()
    return max(end, noticed + warning)


def superseded_archives(archives, now=None):
    """The good archives in ``archives`` that a newer good one of the same platform/space replaces.

    A deleted space has nothing left to protect.
    """
    from apps.backup.models import BackupArchive

    replaced_by = _replaced_by()
    over = models.Q(pk__in=extra_days_over(last_complete_archives(), now))
    return archives.filter(status=BackupArchive.Status.AVAILABLE).filter(
        models.Q(scope=BackupArchive.Scope.MAKERSPACE, makerspace__isnull=True)
        | replaced_by(COMPLETE) | ((LACKING | over) & replaced_by(models.Q())))


def last_complete_archives():
    """The newest complete archive of the platform and of each space whose later ones all lack files."""
    from apps.backup.models import BackupArchive

    replaced_by = _replaced_by()
    return (BackupArchive.objects
            .filter(COMPLETE, status=BackupArchive.Status.AVAILABLE, expires_at__isnull=False)
            .exclude(scope=BackupArchive.Scope.MAKERSPACE, makerspace__isnull=True)
            .filter(replaced_by(models.Q())).exclude(replaced_by(COMPLETE)))


def mark_last_complete(rows, last_complete):
    """``rows`` with ``is_last_complete``, for a list that shows the end date."""
    return rows.annotate(is_last_complete=models.Exists(last_complete.filter(pk=models.OuterRef("pk"))))


def _replaced_by():
    """``replaced_by(rule)``: a newer good archive that fits ``rule`` takes the place of the outer one."""
    from apps.backup.models import BackupArchive

    outer = models.OuterRef
    good = BackupArchive.objects.filter(status=BackupArchive.Status.AVAILABLE, scope=outer("scope")).filter(
        models.Q(scope=BackupArchive.Scope.DEPLOYMENT) | models.Q(makerspace_id=outer("makerspace_id")))
    newer = good.filter(models.Q(completed_at__gt=outer("completed_at"))
                        | models.Q(completed_at=outer("completed_at"), pk__gt=outer("pk")))
    stand_in = models.Q(trigger__in=STAND_INS)

    def replaced_by(rule):
        return models.Exists(newer.filter(rule).exclude(stand_in)) | (
            stand_in & (models.Exists(good.filter(rule).exclude(stand_in)) | models.Exists(newer.filter(rule))))

    return replaced_by


def replacements(archive, now=None):
    """The archives ``superseded_archives`` counts against ``archive``, newest first."""
    from apps.backup.models import BackupArchive

    good = newer_good(archive)
    if not files_missing(archive.manifest) and not extra_days_over(BackupArchive.objects.filter(pk=archive.pk), now):
        good = good.filter(COMPLETE)
    return good


def newer_good(archive):
    """Those that could take the place of ``archive``, whether or not they lack files, newest first."""
    from apps.backup.models import BackupArchive

    good = BackupArchive.objects.filter(
        status=BackupArchive.Status.AVAILABLE, scope=archive.scope, makerspace_id=archive.makerspace_id,
    ).exclude(pk=archive.pk).order_by("-completed_at", "-pk")
    newer = models.Q(completed_at__gt=archive.completed_at) | models.Q(completed_at=archive.completed_at, pk__gt=archive.pk)
    if archive.trigger in STAND_INS:
        return good.filter(newer | ~models.Q(trigger__in=STAND_INS))
    return good.filter(newer).exclude(trigger__in=STAND_INS)


def is_usable(archive, now=None):
    """Whether an archive may still be downloaded, copied offsite or restored."""
    from apps.backup.models import BackupArchive

    if archive is None or archive.status != BackupArchive.Status.AVAILABLE or archive.expires_at is None:
        return False
    now = now or timezone.now()
    return archive.expires_at > now or not superseded_archives(
        BackupArchive.objects.filter(pk=archive.pk), now).exists()


def _is_nightly(archive):
    return archive.backup_run_id is not None or archive.trigger == "nightly"


def archive_expires_at(archive, completed_at, retention_days):
    if not _is_nightly(archive):
        return completed_at + timedelta(days=retention_days)
    if is_weekly_copy(archive, completed_at):
        return completed_at + timedelta(weeks=WEEKLY_KEEP_WEEKS)
    return completed_at + timedelta(days=DAILY_KEEP_DAYS)
