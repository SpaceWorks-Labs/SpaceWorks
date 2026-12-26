"""Archive downloads share the live-stream slots, so slow ones never take every thread (review G3-3).

The three archive download addresses are served by the ``live`` service, one thread per download for as long as
the reader takes. At most a few run at once; the next gets 503 before its one-use link is used up.
"""
import re

from django.http import JsonResponse
from django.utils.translation import gettext

from apps.operations import live_slots

ARCHIVE_DOWNLOAD = re.compile(r"^/api/v1/(?:backups/(?:download|selfhost-moves)|data-exports/download)/")
RETRY_SECONDS = 60


class ArchiveDownloadSlotMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not ARCHIVE_DOWNLOAD.match(request.path_info):
            return self.get_response(request)
        release = live_slots.acquire("archive-download")  # one key: its per-key cap is the download cap
        if release is None:
            return JsonResponse(
                {"detail": gettext("Too many files are being downloaded. Try again in a minute."),
                 "code": "download_busy"},
                status=503, headers={"Retry-After": str(RETRY_SECONDS), "Cache-Control": "no-store"})
        try:
            response = self.get_response(request)
        except BaseException:
            release()
            raise
        response._resource_closers.append(release)  # runs on the last byte and on a disconnect
        return response
