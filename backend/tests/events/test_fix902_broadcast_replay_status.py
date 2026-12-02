"""A same-key replay of composer creation answers the recorded status (201), with the same body."""
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from apps.events.models_broadcasts import EventBroadcast
from tests.events.lane_d_helpers import fixture

pytestmark = pytest.mark.django_db

BODY = {"subject": "Hello", "body": "Welcome {{ name }}", "statuses": ["registered"], "attendance": "any",
        "render_schema_version": 2, "design": "classic", "ctas": []}


def _post(client, path, key, body=BODY):
    return client.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=str(key))


def test_same_key_replay_returns_recorded_201_and_identical_body(monkeypatch):
    space, actor, member, event, registration = fixture(monkeypatch)
    client = APIClient()
    client.force_authenticate(actor)
    path = f"/api/v1/admin/events/{event.pk}/broadcasts/"
    key = uuid4()
    first = _post(client, path, key)
    assert first.status_code == 201, first.content
    replay = _post(client, path, key)
    assert replay.status_code == 201, replay.content
    assert replay.json() == first.json()
    assert EventBroadcast.objects.filter(event=event).count() == 1


def test_new_key_with_open_draft_still_reopens_with_200(monkeypatch):
    space, actor, member, event, registration = fixture(monkeypatch)
    client = APIClient()
    client.force_authenticate(actor)
    path = f"/api/v1/admin/events/{event.pk}/broadcasts/"
    first = _post(client, path, uuid4())
    assert first.status_code == 201, first.content
    again = _post(client, path, uuid4())
    assert again.status_code == 200, again.content
    assert again.json() == first.json()
