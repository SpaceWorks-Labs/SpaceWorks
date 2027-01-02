"""Whose turn it is tonight (decision 2476): no space's fairness depends on an error path being caught.

A try counts only when work on the space could begin: a busy lock, lease or restore gives it back.
A waiting nightly row keeps in its manifest how often it was taken up tonight and when, written before anything
that could end the process. The manifest is written anew when the archive is built. Spaces not taken up tonight
go first; a row taken up ``MAX_ATTEMPTS`` times and still waiting ends as failed.
"""

from datetime import datetime, timedelta, timezone as dt_timezone

from django.db import transaction

from apps.audit import services as audit
from apps.backup.models import BackupArchive
from apps.backup.operation_lock import OperationLockUnavailable, deployment_operation_lock
from apps.backup.services_archive_failures import _fail_archive
from apps.core.lock_order import lock_audited_rows
from apps.operations.sweep_isolation import keep_going

NIGHTLY_INTERVAL = timedelta(hours=20)
MAX_ATTEMPTS = 3
FAILURE_ALERT_THRESHOLD = 3
SPENT = "The nightly backup was tried three times and did not start; inspect server logs."
NEVER = datetime.min.replace(tzinfo=dt_timezone.utc)


def _waiting():
    return BackupArchive.objects.filter(scope=BackupArchive.Scope.MAKERSPACE, trigger=BackupArchive.Trigger.NIGHTLY,
                                        status=BackupArchive.Status.PENDING)


def _tried_at(manifest, now):
    """When it was last taken up, if that was tonight."""
    text = (manifest or {}).get("attempted_at")
    at = datetime.fromisoformat(text) if text else None
    return at if at and at > now - NIGHTLY_INTERVAL else None


@transaction.atomic
def _store(archive_id, attempts, at):
    lock_audited_rows(_waiting().filter(pk=archive_id), role="lock_only").update(
        manifest={"attempts": attempts, "attempted_at": at.isoformat()} if attempts else {})


def take_up(archive, now):
    before = archive.manifest.get("attempts", 0) if _tried_at(archive.manifest, now) else 0
    _store(archive.pk, before + 1, now)


def give_back(archive_id):
    """Another backup or a restore was at work: that was no attempt of this space."""
    row = _waiting().filter(pk=archive_id).first()
    if row and row.manifest.get("attempts"):
        _store(row.pk, row.manifest["attempts"] - 1, datetime.fromisoformat(row.manifest["attempted_at"]))


def give_back_if_locked(archive_id, exc):
    if isinstance(exc, OperationLockUnavailable):
        with keep_going("backup.nightly_give_back", archive_id=str(archive_id)):
            give_back(archive_id)


def end_spent():
    spent = [archive_id for archive_id, manifest in _waiting().values_list("pk", "manifest")
             if (manifest or {}).get("attempts", 0) >= MAX_ATTEMPTS]
    if not spent:
        return
    try:
        with deployment_operation_lock():
            for archive_id in spent:
                with keep_going("backup.nightly_spent", archive_id=str(archive_id)):
                    if _fail_archive(archive_id, None, SPENT, expected_status=BackupArchive.Status.PENDING):
                        note_repeated_failure(BackupArchive.objects.get(pk=archive_id))
    except OperationLockUnavailable:
        return  # a run is at work, perhaps still waiting to copy these rows


def note_repeated_failure(archive):
    """The audit entry once a space's last nights all failed."""
    recent = list(BackupArchive.objects.filter(
        makerspace=archive.makerspace, scope=BackupArchive.Scope.MAKERSPACE, trigger=BackupArchive.Trigger.NIGHTLY,
    ).order_by("-created_at", "pk").values_list("status", flat=True)[:FAILURE_ALERT_THRESHOLD])
    if recent == [BackupArchive.Status.FAILED] * FAILURE_ALERT_THRESHOLD:
        audit.record(None, "backup.nightly_repeated_failure", makerspace=archive.makerspace, target=archive,
                     meta={"consecutive_failures_at_least": FAILURE_ALERT_THRESHOLD})


def in_turn(spaces, now):
    """``spaces`` (annotated with ``last_attempt``) with the ones not yet tried tonight first, oldest first."""
    tried = {space_id: at for space_id, manifest in _waiting().values_list("makerspace_id", "manifest")
             if (at := _tried_at(manifest, now))}
    return sorted(spaces, key=lambda space: (
        space.pk in tried, tried.get(space.pk) or space.last_attempt or NEVER, space.pk))
