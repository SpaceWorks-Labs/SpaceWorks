"""Round 7: staff review of a failed kiosk replay is an append-once natural key.

replay_recovery_service.py:61-65 - once a failed ReplayCommand carries a
resolution, the SAME (resolution_code, replacement) returns it unchanged and any
other resolution is 409 replay_resolution_conflict. The failed attempt is the
retained-failure row the recovery suite builds (test_recovery_routes_cx11b_g4.py).
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests.models import ReplayCommand
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_audit]
CASES = {"apps.hardware_requests.replay_recovery_views.ReplayRecoveryResolveView:POST": ("acknowledged_no_change",)}
BODY = {"resolution_code": "acknowledged_no_change"}


def _reviewed(settings):
    from tests.makerspaces.station_support_cx11b_g4 import station_world
    w = station_world(False, settings)
    now = timezone.now()
    row = ReplayCommand.objects.create(makerspace=w.space, station=w.station, actor=w.user,
        operator_lease_id=w.lease.pk, station_session_id=w.lease.station_session_id,
        station_version=w.lease.station_version, client_command_id=uuid4(), aggregate_id=uuid4(),
        payload_fingerprint="f" * 64, operation_kind="assign_box", operation_version=1, sequence=1,
        client_created_at=now, expires_at=now + timedelta(minutes=10), state="failed", completed_at=now,
        failure_code="box_mismatch", failure_detail="Retained failure", subject_request=w.request)
    url = reverse("hardware_requests:admin-kiosk-replay-resolve", kwargs={"pk": row.pk})
    first = w.client.post(url, BODY, format="json")
    assert first.status_code == 200, first.data
    row.refresh_from_db()
    assert (row.state, row.resolution_code, row.resolved_by_id) == ("failed", "acknowledged_no_change", w.user.pk)
    assert str(first.data["id"]) == str(row.pk)
    assert AuditLog.objects.filter(action="kiosk.replay_resolved", makerspace=w.space).count() == 1
    return w, url, first


def test_resolve_retry_returns_the_recorded_review_without_writing(settings):
    w, url, first = _reviewed(settings)
    before = effects()
    replay = w.client.post(url, BODY, format="json")
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


def test_resolve_with_a_different_resolution_is_a_typed_conflict(settings):
    w, url, _first = _reviewed(settings)
    before = effects()
    refused = w.client.post(url, {"resolution_code": "replaced_online", "replacement_command_id": str(uuid4())},
                            format="json")
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "replay_resolution_conflict")
        unchanged(before)
