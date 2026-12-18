"""EVT-GAP-B2 states cells for the event and series cover-image routes (POST upload URL, PUT attach, DELETE clear).

Observed contract (services_images / services_series_images carry no status gate): the cover is owned by these
three routes in EVERY lifecycle state, so a published, a cancelled and a completed event or series all upload,
attach and clear with the exact effect (the key lands on the row and an audit row is written; clearing empties it).
Live proofs of the same route bodies: test_image.py (event) and test_cover_reservations_cx7_r1.py (both kinds).
"""
from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import Event, EventSeries
from tests.events.test_image import client_for, make_event, make_manager, make_space, mock_public_storage

pytestmark = pytest.mark.django_db
STATES = ["published", "cancelled", "completed"]


def _owner(kind, space, status):
    if kind == "event":
        owner = make_event(space)
        Event.objects.filter(pk=owner.pk).update(status=status)
        return owner, "admin-event-image", "event.image_updated", "event.image_removed"
    start = timezone.now() + timedelta(days=1)
    owner = EventSeries.objects.create(
        makerspace=space, title="Cover", recurrence_timezone="UTC", dtstart_local_date=start.date(),
        dtstart_local_time=time(12), recurrence_rule="FREQ=WEEKLY", duration_minutes=60, status=status)
    return owner, "admin-event-series-image", "event.series_image_updated", "event.series_image_removed"


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("kind", ["event", "series"])
def test_cover_uploads_attaches_and_clears_in_every_state(kind, status, monkeypatch, settings):
    settings.PUBLIC_IMAGE_BASE_URL = "http://cdn.test/public-images"
    mock_public_storage(monkeypatch)
    space = make_space(f"evtb2-{kind}-{status}")
    client = client_for(make_manager(f"evtb2-img-{kind}-{status}", space))
    owner, route, updated, removed = _owner(kind, space, status)
    url = reverse(route, kwargs={"pk": owner.pk})
    upload = client.post(url, {"content_type": "image/png", "filename": "poster.png"}, format="json")
    assert upload.status_code == 201
    key = upload.data["object_key"]
    assert key.startswith(f"{'event' if kind == 'event' else 'event-series'}/{space.id}/")
    attached = client.put(url, {"object_key": key}, format="json")
    assert attached.status_code == 200, attached.data
    owner.refresh_from_db()
    assert owner.image_key == key and owner.status == status
    assert AuditLog.objects.filter(makerspace=space, action=updated).count() == 1
    cleared = client.delete(url)
    assert cleared.status_code == 200, cleared.data
    owner.refresh_from_db()
    assert owner.image_key == "" and AuditLog.objects.filter(makerspace=space, action=removed).count() == 1
