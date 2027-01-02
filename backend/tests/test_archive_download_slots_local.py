"""Archive downloads are counted on their own, per process and per person (reviews G3-3, G3-7)."""
import pytest
from django.http import HttpResponse, StreamingHttpResponse
from django.test import RequestFactory

from apps.operations import download_slots, live_slots
from apps.operations.download_slots import ArchiveDownloadSlotMiddleware, DownloadBusy, admit_for

PATH = "/api/v1/data-exports/download/0f9b1c2e-0000-4000-8000-000000000001/token"


def _start(person=None):
    def view(request):
        admit_for(request)(person)
        return StreamingHttpResponse(iter([b"x"]))

    return ArchiveDownloadSlotMiddleware(view)(RequestFactory().get(PATH))


def test_downloads_have_their_own_threads_and_a_closed_one_frees_its_slot(monkeypatch):
    monkeypatch.setenv("LIVE_THREADS", "32")
    held = [_start() for _ in range(live_slots.download_threads())]
    refused = _start()
    assert refused.status_code == 503 and refused["Retry-After"] == "60" and b"download_busy" in refused.content
    held.pop().close()
    again = _start()
    assert again.status_code == 200
    for response in (*held, again):
        response.close()
        response.close()
    assert download_slots.running_downloads() == 0


def test_full_live_streams_refuse_no_download(monkeypatch):
    monkeypatch.setenv("LIVE_THREADS", "32")
    streams = [live_slots.acquire(person) for person in range(live_slots._process_cap())]
    try:
        assert len(streams) == 24 and live_slots.acquire("one more") is None
        response = _start()
        assert response.status_code == 200
        response.close()
    finally:
        for release in streams:
            release()


def test_one_person_holds_two_and_others_still_download(monkeypatch):
    monkeypatch.setenv("LIVE_THREADS", "32")
    held = [_start(7), _start(7)]
    with pytest.raises(DownloadBusy):
        _start(7)
    held.append(_start(8))
    assert download_slots.running_downloads() == 3  # the refused one gave its slot back
    for response in held:
        response.close()
    assert download_slots.running_downloads() == 0 and not download_slots._people


def test_a_web_server_without_extra_threads_refuses_no_download(monkeypatch):
    monkeypatch.setenv("LIVE_THREADS", "0")
    response = _start(7)
    assert response.status_code == 200
    response.close()


def test_an_ordinary_path_takes_no_slot():
    ArchiveDownloadSlotMiddleware(lambda _request: HttpResponse())(RequestFactory().get("/api/v1/health"))
    assert download_slots.running_downloads() == 0
