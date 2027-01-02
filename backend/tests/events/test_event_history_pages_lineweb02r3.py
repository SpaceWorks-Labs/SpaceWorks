"""Line-web-02-r3 F3: `?paged=1` pages each event-history list (24 a page); the old shape stays the default."""
from datetime import datetime, timezone

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.events import views_event_history

EVENT = {"id": 1, "title": "Talk", "starts_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
         "ends_at": datetime(2026, 1, 1, 2, tzinfo=timezone.utc), "location": "", "status": "published",
         "timezone_name": "Asia/Kolkata"}


def _fake_history(_space, _user, *, paged=None):
    rows = [{"registration_id": index, "status": "attended", "event": EVENT} for index in range(30, 0, -1)]
    counts = {"registered": 30, "attended": 30, "cancelled": 0, "speaking": 0}
    if paged is None:
        return {"counts": counts, "registrations": rows, "speaking": []}
    return {"counts": counts, "registrations": paged("registrations", rows, dict), "speaking": paged("speaking", [], dict)}


def _get(monkeypatch, query):
    monkeypatch.setattr(views_event_history, "history_for_space", _fake_history)
    request = Request(APIRequestFactory().get("/api/v1/member/makerspaces/3/event-history/" + query))
    return views_event_history._history(request, None, None)


def test_paged_history_answers_a_standard_page_per_list(monkeypatch):
    first = _get(monkeypatch, "?paged=1")
    assert first["registrations"]["count"] == 30 and len(first["registrations"]["results"]) == 24
    assert "page=2" in first["registrations"]["next"] and "list=registrations" in first["registrations"]["next"]
    assert first["registrations"]["previous"] is None
    assert first["speaking"] == {"count": 0, "next": None, "previous": None, "results": []}
    second = _get(monkeypatch, "?paged=1&list=registrations&page=2")
    assert [row["registration_id"] for row in second["registrations"]["results"]] == list(range(6, 0, -1))
    assert second["registrations"]["next"] is None


def test_without_paged_the_old_shape_is_kept_and_a_bad_list_is_refused(monkeypatch):
    legacy = _get(monkeypatch, "")
    assert isinstance(legacy["registrations"], list) and len(legacy["registrations"]) == 30
    with pytest.raises(ValidationError):
        _get(monkeypatch, "?paged=1&list=everything")
