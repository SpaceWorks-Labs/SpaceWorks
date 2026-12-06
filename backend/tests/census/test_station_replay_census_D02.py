"""Fresh PIN-session admissions exercise both station writers and their keyed items."""
from datetime import datetime
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventBadgePrint, EventCheckInEvent
from apps.events.serializers_badge_prints import BadgeReceiptBatchSerializer
from apps.events.serializers_checkin_offline import OfflineCheckInSyncRequestSerializer
from apps.events.services_station import resolve_session, STATION_COOKIE_NAME
from apps.events.checkin_tokens import build_lease
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.checkin_helpers import make_member, register
from tests.events.test_event_checkin_station import STATION_HEADERS
from tests.events.test_station_badge_routes_cx5 import desk as station_desk, station_settings  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {
    "apps.events.views_station_badges.EventStationBadgeReceiptsView:POST": ("same", "changed"),
    "apps.events.views_checkin_station.EventStationSyncView:POST": ("same", "changed"),
}


def _case(desk, sync):
    space, event, _actor, _person, registration, credentials, client = desk
    receipt = {"operation_id": str(uuid4()), "registration_id": registration.pk,
               "stock": "a6-portrait", "role": "attendee"}
    if sync:
        _event, credential, session = resolve_session(credentials["public_token"], client.cookies[STATION_COOKIE_NAME].value)
        _lease, token = build_lease(event, kind="station", session_id=session, station_version=credential.version)
        body = {"lease_token": token, "operations": [{"operation_id": str(uuid4()),
            "checkin_token": str(registration.checkin_token), "reported_occurred_at": timezone.now().isoformat()}],
            "badge_receipts": [receipt]}
        schema, key, name = OfflineCheckInSyncRequestSerializer, "badge_receipts", "event-check-in-station-sync"
    else:
        body, schema, key, name = {"receipts": [receipt]}, BadgeReceiptBatchSerializer, "receipts", "event-check-in-station-badge-receipts"
    url = reverse(name, kwargs={"public_token": credentials["public_token"]})
    validator = schema(data=body)
    assert validator.is_valid() is True, validator.errors
    started = timezone.now()
    first = client.post(url, body, format="json", **STATION_HEADERS)
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    if sync:
        checkin = EventCheckInEvent.objects.get(operation_id=body["operations"][0]["operation_id"])
        assert checkin.registration_id == registration.pk
        assert set(first.data) == {"recorded_at", "results", "badge_receipts"}
        assert [{**row, "operation_id": str(row["operation_id"])} for row in first.data["results"]] == [{
            "operation_id": body["operations"][0]["operation_id"], "outcome": "applied",
            "registration_id": registration.pk, "attended_at": first.data["results"][0]["attended_at"]}]
        assert datetime.fromisoformat(first.data["results"][0]["attended_at"].replace("Z", "+00:00")) == checkin.attended_at
        assert started <= datetime.fromisoformat(first.data["recorded_at"].replace("Z", "+00:00")) <= timezone.now()
        assert first.data["badge_receipts"] == {"recorded": 1, "duplicates": 0}
    else:
        assert first.data == {"recorded": 1, "duplicates": 0}
    assert EventBadgePrint.objects.filter(event=event, operation_id=receipt["operation_id"]).count() == 1
    return client, url, body, key, schema, first


@pytest.mark.parametrize("sync", [False, True])
def test_station_identical_retry_has_one_print_and_only_its_documented_sync_summary(station_desk, sync):
    client, url, body, _key, _schema, _first = _case(station_desk, sync)
    before = effects()
    audits = {row["id"]: row for row in AuditLog.objects.values()}
    retry = client.post(url, body, format="json", **STATION_HEADERS)
    assert retry.status_code == 200, retry.data
    if not sync:
        assert retry.data == {"recorded": 0, "duplicates": 1}
        unchanged(before)
        return
    assert set(retry.data) == {"recorded_at", "results", "badge_receipts"}
    assert retry.data["badge_receipts"] == {"recorded": 0, "duplicates": 1}
    assert [{**row, "operation_id": str(row["operation_id"])} for row in retry.data["results"]] == [
        {"operation_id": body["operations"][0]["operation_id"], "outcome": "duplicate_operation"}]
    after = effects()
    assert before.observed_at <= datetime.fromisoformat(retry.data["recorded_at"].replace("Z", "+00:00")) <= after.observed_at
    current = {row["id"]: row for row in AuditLog.objects.values()}
    assert {pk: current[pk] for pk in audits} == audits
    added = [row for pk, row in current.items() if pk not in audits]
    assert len(added) == 1
    assert added[0]["makerspace_id"] == station_desk[0].pk
    assert before.observed_at <= added[0]["created_at"] <= after.observed_at
    assert (added[0]["action"], added[0]["actor_id"], added[0]["target_id"], added[0]["meta"]) == (
        "event.checkin_sync_processed", None, str(station_desk[1].pk), {
            "lease_id": str(resolve_session(station_desk[5]["public_token"], client.cookies[STATION_COOKIE_NAME].value)[2]),
            "station_version": resolve_session(station_desk[5]["public_token"], client.cookies[STATION_COOKIE_NAME].value)[1].version,
            "operation_count": 1, "outcomes": {"duplicate_operation": 1}})
    assert {k: v for k, v in after.items() if k != "audit.AuditLog"} == {
        k: v for k, v in before.items() if k != "audit.AuditLog"}
    assert after.callbacks == before.callbacks


@pytest.mark.parametrize("sync", [False, True])
def test_station_changed_badge_intent_is_a_typed_conflict_without_more_effects(station_desk, sync):
    client, url, body, key, schema, _first = _case(station_desk, sync)
    changed = {**body, key: [{**body[key][0], "stock": "a5-landscape"}]}
    validator = schema(data=changed)
    assert validator.is_valid() is True, validator.errors
    before = effects()
    refused = client.post(url, changed, format="json", **STATION_HEADERS)
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    unchanged(before)


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-19: offline sync treats a changed local check-in token as a duplicate operation")
def test_station_changed_checkin_subject_under_the_same_operation_is_a_typed_conflict(station_desk):
    space, event = station_desk[:2]
    other = register(event, make_member(space, "d02-other-station-subject"))
    client, url, body, _key, schema, first = _case(station_desk, True)
    assert first.status_code == 200
    changed = {**body, "operations": [{**body["operations"][0], "checkin_token": str(other.checkin_token)}]}
    validator = schema(data=changed)
    assert validator.is_valid() is True, validator.errors
    before = effects()
    refused = client.post(url, changed, format="json", **STATION_HEADERS)
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before)
