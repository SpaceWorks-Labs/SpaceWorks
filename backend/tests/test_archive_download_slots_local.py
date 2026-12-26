"""Archive downloads are counted and their slot comes back when the answer is closed (review G3-3)."""
from django.http import HttpResponse, StreamingHttpResponse
from django.test import RequestFactory

from apps.operations import live_slots
from apps.operations.download_slots import ArchiveDownloadSlotMiddleware

PATH = "/api/v1/data-exports/download/0f9b1c2e-0000-4000-8000-000000000001/token"


def test_downloads_are_capped_and_a_closed_answer_frees_its_slot():
    middleware = ArchiveDownloadSlotMiddleware(lambda _request: StreamingHttpResponse(iter([b"x"])))
    request = RequestFactory().get(PATH)
    held = [middleware(request) for _ in range(live_slots.STREAMS_PER_USER)]
    try:
        refused = middleware(request)
        assert refused.status_code == 503 and refused["Retry-After"] == "60"
        held.pop().close()  # also what the server does when the reader goes away
        held.append(middleware(request))
        assert held[-1].status_code == 200
    finally:
        for response in held:
            response.close()
    assert live_slots.open_streams() == 0


def test_other_addresses_are_not_counted():
    middleware = ArchiveDownloadSlotMiddleware(lambda _request: HttpResponse())
    middleware(RequestFactory().get("/api/v1/health/"))
    assert live_slots.open_streams() == 0
