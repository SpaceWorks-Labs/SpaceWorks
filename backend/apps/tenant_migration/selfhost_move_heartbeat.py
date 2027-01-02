"""Progress time of a running self-host export (review G3-8).

A large space takes hours to copy, so the age of the click says nothing about whether the worker lives.
The worker writes ``heartbeat_at`` every minute, on a thread and connection of its own; the
interrupted-export sweep reads it. ``updated_at`` stays as ``start_export`` left it, so a beat older than
that belongs to an earlier attempt.
"""
import logging
from contextlib import contextmanager
from datetime import timedelta
from threading import Event, Thread

from django.db import close_old_connections, connections
from django.db.models import F, Q
from django.utils import timezone

from .models_selfhost_move import SelfHostMoveRequest

logger = logging.getLogger(__name__)

BEAT_SECONDS = 60
#: A worker that has started and then says nothing for this long is gone.
SILENT_SECONDS = 300


def beat(move_id, attempt):
    """Write one beat. False once this attempt is no longer the one exporting."""
    return bool(SelfHostMoveRequest.objects.filter(
        pk=move_id, export_attempt=attempt, status=SelfHostMoveRequest.Status.EXPORTING,
    ).update(heartbeat_at=timezone.now()))


def interrupted(now, lease_seconds):
    """Moves whose worker said nothing: minutes once it had started, the lease while still queued."""
    started = Q(heartbeat_at__gte=F("updated_at"))
    silent = started & Q(heartbeat_at__lte=now - timedelta(seconds=SILENT_SECONDS))
    queued = (Q(heartbeat_at__isnull=True) | Q(heartbeat_at__lt=F("updated_at"))) & Q(
        updated_at__lte=now - timedelta(seconds=lease_seconds))
    return Q(status=SelfHostMoveRequest.Status.EXPORTING) & (silent | queued)


def _try_beat(move_id, attempt):
    try:
        return beat(move_id, attempt)
    except Exception:  # one missed beat is no lost export; the next one tries again
        logger.warning("selfhost_move_heartbeat_failed", extra={"move_id": str(move_id)}, exc_info=True)
        close_old_connections()
        return True


@contextmanager
def exporting_heartbeat(move_id, attempt):
    stop = Event()

    def run():
        try:
            while not stop.wait(BEAT_SECONDS):
                if not _try_beat(move_id, attempt):
                    return
        finally:
            connections.close_all()  # this thread's own connection only

    _try_beat(move_id, attempt)
    thread = Thread(target=run, name=f"selfhost-move-{move_id}", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
