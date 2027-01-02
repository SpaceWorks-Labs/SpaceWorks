"""Item 1 (EVT-NOTIFY-2): the real HTTP routes for the composer preview/schedule hold an admission."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events.programme.broadcast_preview import create_composer
from tests.events.collab_helpers import client_for
from tests.events.lane_d_helpers import fixture

pytestmark = pytest.mark.django_db


def _campaign(event, actor):
    return create_composer(event, actor, {"subject": "A maker update", "body": "Welcome {{ name }}",
        "statuses": ["registered"], "attendance": "any", "render_schema_version": 2,
        "design": "classic", "ctas": [{"kind": "navigation", "label": "Ticket", "target": "ticket"}]}, uuid4())


def test_preview_then_schedule_over_http_succeed_under_strict_admission(monkeypatch):
    space, actor, member, event, registration = fixture(monkeypatch)
    campaign = _campaign(event, actor)
    client = client_for(actor)
    base = [event.pk, campaign.pk]
    preview = client.post(reverse("events-programme-admin-broadcasts-preview", args=base),
                          {"operation_id": str(uuid4()), "expected_version": 1}, format="json")
    assert preview.status_code == 200, preview.content
    assert preview.data["recipient_count"] == 1
    body = {"operation_id": str(uuid4()), "expected_version": 1, "preview_id": preview.data["preview_id"],
            "revision": preview.data["revision"], "recipient_count": 1, "confirm": True,
            "available_at": (timezone.now() + timedelta(minutes=1)).isoformat()}
    scheduled = client.post(reverse("events-programme-admin-broadcasts-schedule", args=base), body, format="json")
    assert scheduled.status_code == 200, scheduled.content
    assert scheduled.data["status"] == "scheduled"
