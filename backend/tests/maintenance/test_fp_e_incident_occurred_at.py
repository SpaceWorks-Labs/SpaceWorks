"""Both incident create routes and staff triage use the clock-skew limit."""

from datetime import datetime, timedelta, timezone as dt_timezone

import pytest
from django.utils import timezone

from apps.maintenance.incidents.models import Incident
from tests.maintenance.test_incident_register_l3a import _world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 6, 1, 12, tzinfo=dt_timezone.utc)


@pytest.mark.parametrize("entry", ["member", "staff", "staff-patch"])
def test_incident_accepts_five_minutes_of_clock_skew(monkeypatch, entry):
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    w = _world("fp-e-incident")
    actor = w.member if entry == "member" else w.head
    client = authenticated_client(actor)
    root = "member" if entry == "member" else "admin"
    url = f"/api/v1/{root}/makerspaces/{w.space.pk}/incidents"
    submit = client.post
    body = {"title": "Guard slipped", "machine_id": w.machine.pk}
    if entry == "staff-patch":
        created = client.post(url, body, format="json")
        assert created.status_code == 201, created.content
        url = f"/api/v1/admin/incidents/{created.json()['id']}"
        submit = client.patch
        body = {}

    limit = NOW + timedelta(minutes=5)
    accepted = submit(url, {**body, "occurred_at": limit.isoformat()}, format="json")
    assert accepted.status_code == (200 if entry == "staff-patch" else 201), accepted.content
    rejected = submit(url, {**body, "occurred_at": (limit + timedelta(seconds=1)).isoformat()}, format="json")
    assert rejected.status_code == 400, rejected.content
    assert rejected.json() == {
        "code": ["occurred_at_in_future"],
        "occurred_at": ["The incident time cannot be more than five minutes in the future."],
    }
    assert Incident.objects.get(makerspace=w.space).occurred_at == limit
