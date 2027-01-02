"""Nightly one-space archives for every live makerspace (owner decision #111 Q4).

The same "automatic backups" switch that runs the nightly whole-platform backup turns
these on. Each beat tick builds at most ``spaces_per_tick()`` archives, oldest attempt
first. Where the file storage keeps no versions, the spaces of one tick are closed to
changes together and share one wait (``space_pause``). Failed attempts use the same nightly cooldown as successful ones. An attempt that
never started (another backup held the lock, or the worker stopped) is picked up again by
the next tick. Archives build one at a time under the deployment lease, exactly like a
"Back up now".
"""

import logging
from contextlib import nullcontext
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Max, Q
from django.utils import timezone

from apps.backup import space_pause
from apps.backup.moved_spaces import leaving_ids, moving_ids, stopped_move_ids
from apps.backup.models import BackupArchive, PlatformBackupSettings
from apps.backup.nightly_turns import NIGHTLY_INTERVAL, end_spent, give_back, in_turn, note_repeated_failure, take_up
from apps.makerspaces.servability import servable_queryset
from apps.operations.sweep_isolation import keep_going

SPACES_PER_TICK = 2
TICK_SECONDS = 600  # the beat entry "scheduled-space-backups"
DUE_SINCE = "backup:nightly-due-since"
A_WHOLE_NIGHT = timedelta(hours=12)  # from one night's tick to a tick of the next
MISSED_AFTER = timedelta(hours=32)  # a night's last tick starts just under 31 hours after the first of the night before
logger = logging.getLogger(__name__)
_COOLDOWN_STATES = (
    BackupArchive.Status.RUNNING,
    BackupArchive.Status.PROMOTING, BackupArchive.Status.AVAILABLE, BackupArchive.Status.FAILED,
)


def spaces_per_tick(waits=False):
    """How many spaces one tick takes: the ticks that pass during the wait are made up for in the same tick."""
    lost = _pause_seconds() // TICK_SECONDS if waits else 0
    return SPACES_PER_TICK * (1 + lost)


def due_spaces(now=None, limit=SPACES_PER_TICK):
    now = now or timezone.now()
    since = now - NIGHTLY_INTERVAL
    # An archive may wait a night before it is built, so its own age says nothing.
    recent = BackupArchive.objects.filter(
        Q(created_at__gte=since) | Q(started_at__gte=since) | Q(completed_at__gte=since),
        scope=BackupArchive.Scope.MAKERSPACE, trigger=BackupArchive.Trigger.NIGHTLY, makerspace__isnull=False,
        status__in=_COOLDOWN_STATES,
    ).values("makerspace_id")
    nightly = Q(backup_archives__trigger=BackupArchive.Trigger.NIGHTLY,
                backup_archives__scope=BackupArchive.Scope.MAKERSPACE)
    spaces = (servable_queryset().exclude(pk__in=recent).exclude(pk__in=leaving_ids())
              .annotate(last_attempt=Max("backup_archives__created_at", filter=nightly)))
    return in_turn(spaces, now)[:limit]


def run_due_space_backups(limit=None):
    """Build the next due spaces' nightly archives; returns how many completed."""
    enabled = PlatformBackupSettings.objects.filter(pk=1, automatic_backups_enabled=True).exists()
    with keep_going("backup.nightly_missed"):
        _tell_of_missed_nights(enabled)
    if not enabled:
        return 0
    from apps.backup.build_errors import BackupBuildError
    from apps.backup.operation_lock import OperationLockUnavailable
    from apps.backup.services_archives import archives_together

    end_spent()
    if not due_spaces(limit=1):
        return 0
    waits = settings.SPACEWORKS_DEPLOYMENT_MODE != "managed" and bool(space_pause.needed())
    limit = limit or spaces_per_tick(waits)
    archives = []
    for space in due_spaces(limit=None):  # one that cannot be started gives its place to the next
        with keep_going("backup.nightly_space", makerspace_id=space.pk):
            archive = _nightly_archive(space)
            take_up(archive, timezone.now())
            archives.append(archive)
        if len(archives) >= limit:
            break
    try:
        with archives_together(archives) if waits else nullcontext():
            return _run_nightlies(archives)
    except (OperationLockUnavailable, BackupBuildError) as exc:
        # Another backup or a restore is at work. The archives stay pending for the next tick.
        logger.info("space_backups_postponed", extra={"reason": str(exc)})
        for archive in archives:
            give_back(archive.pk)
        return 0
    finally:
        end_spent()


def _nightly_archive(space):
    from apps.backup.services import create_archive

    return BackupArchive.objects.filter(
        scope=BackupArchive.Scope.MAKERSPACE, trigger=BackupArchive.Trigger.NIGHTLY, makerspace=space,
        status=BackupArchive.Status.PENDING,
    ).order_by("created_at").first() or create_archive(
        None, scope=BackupArchive.Scope.MAKERSPACE, makerspace=space,
        trigger=BackupArchive.Trigger.NIGHTLY,
    )


def _run_nightlies(archives):
    from apps.backup.build_errors import BackupBuildError
    from apps.backup.operation_lock import OperationLockUnavailable

    completed, blocked = 0, None
    for archive in archives:
        with keep_going("backup.nightly_space", makerspace_id=archive.makerspace_id):
            try:
                completed += _run_nightly(archive)
            except (OperationLockUnavailable, BackupBuildError) as exc:
                blocked = exc  # the whole run waits for the next tick, which is no fault of this space
        if blocked:
            raise blocked
    return completed


def _run_nightly(archive):
    from apps.backup.services import run_archive

    result = run_archive(archive.pk)
    if result and result.status == BackupArchive.Status.FAILED:
        note_repeated_failure(result)
    return bool(result and result.status == BackupArchive.Status.AVAILABLE)


def _tell_of_missed_nights(enabled):
    """A space that stays due a whole night without a backup or a failed one: nobody else says so.

    Counted from the tick that first saw it due, so neither a new or reopened space nor nightlies just
    switched on are late before their night is over. Switching them off closes the alert.
    """
    from apps.integrations.operation_failure_hooks import spaces_not_backed_up

    now, due = timezone.now(), []
    if enabled:
        turned = BackupArchive.objects.filter(
            scope=BackupArchive.Scope.MAKERSPACE, trigger=BackupArchive.Trigger.NIGHTLY, makerspace__isnull=False,
            completed_at__gte=now - NIGHTLY_INTERVAL).values("makerspace_id")
        due = servable_queryset().exclude(pk__in=turned).exclude(pk__in=moving_ids()).values_list("pk", flat=True)
    seen = cache.get(DUE_SINCE) or {}
    seen = {pk: seen.get(pk, now) for pk in due}
    cache.set(DUE_SINCE, seen, 7 * 24 * 3600)
    late = any(now - first >= A_WHOLE_NIGHT for first in seen.values())
    if late or not seen:  # while some are merely due, an open alert stays as it is
        spaces_not_backed_up(late)


def _pause_seconds():
    return max(settings.BACKUP_PRESIGN_DRAIN_SECONDS, settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS)


def upload_pause_minutes():
    """How long a move, or a backup that has to wait, keeps changes waiting before it copies; rounded up."""
    return -(-_pause_seconds() // 60)


def backup_pause():
    """What a backup on THIS server does to people's work: how many minutes, and what a one-space backup stops.

    0 where both file stores keep versions. A storage that does not answer is shown as one that has to wait.
    """
    waits = cache.get("backup:copy-waits")
    if waits is None:
        waits = space_pause.needed() is not False
        cache.set("backup:copy-waits", waits, 300)
    managed = settings.SPACEWORKS_DEPLOYMENT_MODE == "managed"
    return {"upload_pause_minutes": upload_pause_minutes() if waits else 0,
            "one_space_pause": "none" if not waits else "server" if managed else "space"}


def schedule_overview():
    """One schedule view: the whole-platform nightly backup and the per-space nightlies."""
    from apps.backup.retention import DAILY_KEEP_DAYS, WEEKLY_KEEP_WEEKS

    row = PlatformBackupSettings.load()
    own = Q(backup_archives__scope="makerspace", backup_archives__status="available")
    spaces = servable_queryset().annotate(
        last_nightly_at=Max("backup_archives__completed_at", filter=own & Q(backup_archives__trigger="nightly")),
        last_backup_at=Max("backup_archives__completed_at", filter=own),
    ).order_by("name")
    pause, missed_since, moving = backup_pause(), timezone.now() - MISSED_AFTER, moving_ids()
    stopped = stopped_move_ids()
    return {
        "automatic_backups_enabled": row.automatic_backups_enabled,
        "platform_nightly": "Every night from 00:05, tried again every half hour until 04:35 while another backup runs",
        "spaces_nightly": "Every night between 01:00 and 07:50, a few spaces at a time",
        "spaces_per_tick": spaces_per_tick(pause["one_space_pause"] == "space"),
        "daily_keep_days": DAILY_KEEP_DAYS,
        "weekly_keep_weeks": WEEKLY_KEEP_WEEKS,
        "on_demand_keep_days": row.retention_days,
        "server_restore_key_configured": bool(settings.TENANT_MIGRATION_AGE_RECIPIENT
                                              and settings.TENANT_MIGRATION_AGE_IDENTITY_FILE),
        "last_platform_success_at": row.last_success_at,
        **pause,
        "move_pause_minutes": upload_pause_minutes(),
        "spaces_missed": sum(
            space.created_at < missed_since and (space.last_nightly_at is None or space.last_nightly_at < missed_since)
            for space in spaces if space.pk not in moving) if row.automatic_backups_enabled else 0,
        "spaces": [{"makerspace_id": space.pk, "slug": space.slug, "name": space.name,
                    "last_nightly_at": space.last_nightly_at, "last_backup_at": space.last_backup_at,
                    "not_backed_up_here": space.pk in moving, "move_stopped": space.pk in stopped}
                   for space in spaces],
    }
