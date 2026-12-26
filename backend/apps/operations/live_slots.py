"""How many live-update streams this process holds open.

Each stream keeps one thread of the `live` service until it ends, so one account (or a busy space) must not be
able to take them all: a refused client gets the documented 503 and polls instead.
"""
import logging
import os
import threading
from collections import Counter

from django.conf import settings

logger = logging.getLogger(__name__)

#: Tabs and devices one account may keep live at once.
STREAMS_PER_USER = 6
#: Threads left for health checks and refusals.
SPARE_THREADS = 4
#: Most threads kept for archive downloads.
DOWNLOAD_THREADS = 4

_lock = threading.Lock()
_open = Counter()


def _threads():
    return int(os.environ.get("LIVE_THREADS") or 32)


def download_threads():
    """Threads kept for archive downloads, which streams never take (``download_slots``).

    A server with no extra threads (0) takes one request at a time anyway, so nothing is refused there.
    """
    threads = _threads()
    return min(DOWNLOAD_THREADS, max(threads // 8, 1)) if threads > 0 else DOWNLOAD_THREADS


def _process_cap():
    return getattr(settings, "LIVE_MAX_STREAMS", max(_threads() - SPARE_THREADS - download_threads(), 0))


def open_streams():
    with _lock:
        return sum(_open.values())


def acquire(user_id):
    """A release callable (safe to call twice), or None when this stream is over a cap."""
    with _lock:
        total = sum(_open.values())
        per_user = getattr(settings, "LIVE_MAX_STREAMS_PER_USER", STREAMS_PER_USER)
        if total >= _process_cap() or _open[user_id] >= per_user:
            logger.warning("live_stream_cap_reached", extra={"user_id": user_id, "open_streams": total})
            return None
        _open[user_id] += 1
    held = [True]

    def release():
        with _lock:
            if held[0]:
                held[0] = False
                _open[user_id] -= 1
                if _open[user_id] <= 0:
                    del _open[user_id]

    return release


class Held:
    """A stream that gives its slot back when the response is closed, even if it was never read."""

    def __init__(self, stream, release):
        self._stream, self._release = stream, release

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self._stream)
        except BaseException:
            self._release()
            raise

    def close(self):
        try:
            self._stream.close()
        finally:
            self._release()
