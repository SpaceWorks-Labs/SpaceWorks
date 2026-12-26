"""Archive downloads have threads of their own in the ``live`` service (reviews G3-3, G3-7).

A download holds one thread for as long as the reader takes. At most ``download_threads()`` run at once, and at
most ``DOWNLOADS_PER_PERSON`` of one person. Live streams are counted apart, so neither refuses the other. A
refusal is a 503 that leaves the one-use link unused.
"""
import re
import threading
from collections import Counter

from django.http import JsonResponse
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.operations import live_slots

ARCHIVE_DOWNLOAD = re.compile(r"^/api/v1/(?:backups/(?:download|selfhost-moves)|data-exports/download)/")
DOWNLOADS_PER_PERSON = 2
RETRY_SECONDS = 60

_lock = threading.Lock()
_people = Counter()
_running = 0


def running_downloads():
    with _lock:
        return _running


def _busy_body():
    return {"detail": gettext("Too many files are being downloaded. Try again in a minute."),
            "code": "download_busy"}


class DownloadBusy(APIException):
    status_code = 503
    wait = RETRY_SECONDS  # DRF sends it as Retry-After


class Slot:
    person = None
    held = True

    def admit(self, user_id):
        """Count this download for its person, or refuse it. Call before the link is used up."""
        if user_id is None:
            return
        with _lock:
            if _people[user_id] >= DOWNLOADS_PER_PERSON:
                raise DownloadBusy(_busy_body())
            _people[user_id] += 1
            self.person = user_id

    def release(self):
        global _running
        with _lock:
            if not self.held:
                return
            self.held = False
            _running -= 1
            if self.person is not None:
                _people[self.person] -= 1
                if _people[self.person] <= 0:
                    del _people[self.person]


def _take():
    global _running
    with _lock:
        if _running >= live_slots.download_threads():
            return None
        _running += 1
    return Slot()


def admit_for(request):
    """The view's per-person check; does nothing for a request the middleware did not count."""
    slot = getattr(request, "archive_slot", None)
    return slot.admit if slot else (lambda _user_id: None)


class ArchiveDownloadSlotMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not ARCHIVE_DOWNLOAD.match(request.path_info):
            return self.get_response(request)
        slot = _take()
        if slot is None:
            return JsonResponse(_busy_body(), status=503,
                                headers={"Retry-After": str(RETRY_SECONDS), "Cache-Control": "no-store"})
        request.archive_slot = slot
        try:
            response = self.get_response(request)
        except BaseException:
            slot.release()
            raise
        response._resource_closers.append(slot.release)  # runs on the last byte and on a disconnect
        return response
