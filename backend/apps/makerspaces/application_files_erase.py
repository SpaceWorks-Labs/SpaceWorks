"""Decision 989: removing application-file bytes (replace, erasure, retention, abandoned uploads).

A row is first MARKED `deleting` inside the caller's transaction, then its objects are deleted and the row removed. A
storage outage between the two leaves the marked row behind, and the hourly sweep finishes it, so bytes never outlive
the row that names them and a row never disappears while its bytes remain. Audit entries carry the question key and a
count only, never a file or a hash.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.evidence import storage
from apps.makerspaces.limits_usage import free_storage
from apps.makerspaces.models import MembershipApplicationFile as File

logger = logging.getLogger(__name__)
TERMINAL = ("expired", "canceled", "revoked")  # a request that never became (or no longer is) a membership


def retention_days():
    return int(getattr(settings, "APPLICATION_FILE_RETENTION_DAYS", 90))


def mark(row, *, reason="replaced", actor=None):
    """Caller holds the row lock. The bytes go after the surrounding transaction commits."""
    if row.state != File.State.DELETING:
        row.state = File.State.DELETING
        row.save(update_fields=["state"])
        audit.record(actor, "membership.application_file_removed", makerspace=row.makerspace,
                     target=row.request, meta={"question": row.question_id, "reason": reason})
    transaction.on_commit(lambda: purge_pending(makerspace_id=row.makerspace_id), robust=True)


def _delete_row(row):
    final_ok = storage.delete_object(row.object_key)
    staged_ok = storage.delete_object(storage.staging_key(row.object_key))
    if not (final_ok and staged_ok):
        return False
    with transaction.atomic():
        if row.actual_bytes:
            from apps.makerspaces.models import Makerspace
            space = Makerspace.objects.select_for_update(no_key=True).get(pk=row.makerspace_id)
            free_storage(space, row.actual_bytes)
        File.objects.filter(pk=row.pk, state=File.State.DELETING).delete()
    return True


def purge_pending(*, makerspace_id=None, limit=200):
    """Delete the objects of every `deleting` row (one space or all); returns how many rows went."""
    rows = File.objects.filter(state=File.State.DELETING).order_by("pk")
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    done = 0
    for row in rows[:limit]:
        try:
            done += bool(_delete_row(row))
        except Exception:  # noqa: BLE001 -- storage trouble is retried by the sweep; it never fails the request
            logger.warning("application_file_delete_failed", extra={"file_id": row.pk})
    return done


def erase(rows, *, reason, actor=None):
    """Mark every given row (any state) and delete now. Returns the number of rows marked."""
    marked = 0
    with transaction.atomic():
        for row in list(rows.select_for_update()):
            mark(row, reason=reason, actor=actor)
            marked += 1
    return marked


def erase_for_request(request, *, reason):
    return erase(File.objects.filter(request=request), reason=reason)


def erase_for_user(makerspace_id, user, *, reason):
    """Every file this person uploaded in the space (attached, ready or half-finished)."""
    return erase(File.objects.filter(makerspace_id=makerspace_id, owner=user), reason=reason)


def run_sweep(now=None):
    """Hourly: drop abandoned uploads, drop files of applications that ended, finish pending deletions."""
    now = now or timezone.now()
    marked = 0
    with transaction.atomic():
        stale = File.objects.select_for_update().filter(
            state=File.State.READY, request__isnull=True, expires_at__lt=now)
        for row in list(stale):
            mark(row, reason="abandoned")
            marked += 1
        ended = File.objects.select_for_update(of=("self",)).filter(
            state=File.State.ATTACHED, request__state__in=TERMINAL,
            request__updated_at__lt=now - timedelta(days=retention_days()))
        for row in list(ended):
            mark(row, reason="retention")
            marked += 1
    return {"marked": marked, "deleted": purge_pending()}
