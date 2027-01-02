"""The three downtime writes share the same expected-back boundary."""

from datetime import datetime, timedelta, timezone as dt_timezone

import pytest
from django.utils import timezone

from apps.machines.models import MachineDowntime
from tests.maintenance.l16_helpers import world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 6, 1, 12, tzinfo=dt_timezone.utc)


@pytest.mark.parametrize("entry", ["set-status", "downtime", "service-state"])
@pytest.mark.parametrize("offset", [-1, 0, 60, None], ids=["past", "now", "future", "null"])
def test_expected_back_must_be_future_when_supplied(monkeypatch, entry, offset):
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    w = world("fp-e-back")
    client = authenticated_client(w.manager)
    machine_url = f"/api/v1/admin/machines/{w.machine.pk}"
    baseline = NOW + timedelta(hours=2) if entry == "downtime" else None
    requested = None if offset is None else NOW + timedelta(seconds=offset)
    body = {"expected_back_at": requested.isoformat() if requested else None}

    if entry == "downtime":
        opened = client.post(f"{machine_url}/set-status", {
            "status": "maintenance", "expected_back_at": baseline.isoformat(),
        }, format="json")
        assert opened.status_code == 200, opened.content
        response = client.patch(f"{machine_url}/downtime", body, format="json")
    elif entry == "service-state":
        response = client.post(f"/api/v1/admin/makerspaces/{w.space.pk}/service-state", {
            **body, "subject_type": "machine", "subject_id": w.machine.pk, "in_service": False,
        }, format="json")
    else:
        response = client.post(f"{machine_url}/set-status", {**body, "status": "maintenance"}, format="json")

    periods = MachineDowntime.objects.filter(machine=w.machine)
    if offset in (-1, 0):
        assert response.status_code == 400, response.content
        assert response.json() == {
            "code": ["expected_back_not_future"],
            "expected_back_at": ["Expected back time must be in the future."],
        }
        if baseline is None:
            assert not periods.exists()
        else:
            assert periods.get().expected_back_at == baseline
    else:
        assert response.status_code == 200, response.content
        assert periods.get().expected_back_at == (baseline if requested is None else requested)
