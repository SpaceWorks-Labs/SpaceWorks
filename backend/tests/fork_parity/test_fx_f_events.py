"""Fork parity for recurring events, draft creation and check-in authority."""

from datetime import datetime, time, timedelta
from uuid import uuid4
from unittest.mock import Mock

import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events import services, services_series
from apps.events.checkin_tokens import read_station_cookie
from apps.events.models import Event, EventCheckInEvent, EventRegistration
from apps.events.services_station import STATION_COOKIE_NAME
from apps.makerspaces.models_station_leases import StationSessionRevocation
from tests.bookings.admin_api_helpers import grant
from tests.events import checkin_helpers, collab_helpers


pytestmark = pytest.mark.django_db
STATION_HEADERS = {"HTTP_ORIGIN": "http://localhost:5000", "HTTP_X_STATION_CSRF": "present"}


@pytest.fixture
def series_setup():
    space = checkin_helpers.make_space("fx-f-series")
    actor = checkin_helpers.make_staff(space)
    series, rows = services_series.create_series(
        makerspace=space, actor=actor, title="Open studio", recurrence_timezone="UTC",
        dtstart_local_date=(timezone.now() + timedelta(days=2)).date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY;COUNT=3", duration_minutes=60,
    )
    services_series.publish_series(series, actor=actor)
    series.refresh_from_db()
    return space, series, rows, checkin_helpers.client_for(actor)


def test_unchanged_normalized_schedule_preserves_occurrences_and_registrations(series_setup):
    space, series, rows, client = series_setup
    registration = checkin_helpers.register(rows[0], checkin_helpers.make_member(space))
    url = reverse("admin-event-series-detail", args=[series.pk])
    audits = AuditLog.objects.filter(action="event.series_updated").count()
    response = client.patch(url, {
        "recurrence_rule": "rrule:count=3;interval=1;freq=daily",
        "recurrence_timezone": "UTC", "duration_minutes": 60,
        "dtstart_local_date": series.dtstart_local_date.isoformat(), "dtstart_local_time": "10:00",
    }, format="json")

    assert response.status_code == 200, response.data
    assert response.data["series"]["revision"] == series.revision
    assert response.data["created_occurrence_ids"] == response.data["removed_occurrence_ids"] == []
    assert list(series.occurrences.order_by("pk").values_list("pk", "status")) == [
        (row.pk, Event.Status.PUBLISHED) for row in rows
    ]
    registration.refresh_from_db()
    assert registration.status == EventRegistration.Status.REGISTERED
    assert AuditLog.objects.filter(action="event.series_updated").count() == audits


def test_series_preview_is_read_only_and_apply_notifies_only_occupied_dates(series_setup, monkeypatch):
    space, series, rows, client = series_setup
    checkin_helpers.register(rows[0], checkin_helpers.make_member(space))
    checkin_helpers.register(
        rows[1], checkin_helpers.make_member(space, "cancelled"),
        status=EventRegistration.Status.CANCELLED,
    )
    notify = Mock()
    monkeypatch.setattr(services, "notify_event_lifecycle", notify)
    payload = {"recurrence_rule": "FREQ=DAILY;COUNT=2", "dtstart_local_time": "11:00",
               "effective_from": timezone.now().isoformat()}
    url = reverse("admin-event-series-detail", args=[series.pk])
    audits = AuditLog.objects.count()
    unchanged = client.patch(url + "?dry_run=true", {"duration_minutes": 60}, format="json")
    assert unchanged.status_code == 200
    assert unchanged.data == {"added_dates": [], "cancelled_dates": [], "live_registration_count": 0}
    preview = client.patch(url + "?dry_run=true", payload, format="json")
    assert preview.status_code == 200, preview.data
    assert [datetime.fromisoformat(value) for value in preview.data["cancelled_dates"]] == [row.starts_at for row in rows]
    added = [datetime.fromisoformat(value) for value in preview.data["added_dates"]]
    assert added == [row.starts_at + timedelta(hours=1) for row in rows[:2]]
    assert preview.data["live_registration_count"] == 1
    assert AuditLog.objects.count() == audits
    assert series.occurrences.filter(status=Event.Status.PUBLISHED).count() == 3
    notify.assert_not_called()

    saved = client.patch(url, payload, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["series"]["revision"] == series.revision + 1
    assert list(series.occurrences.filter(status=Event.Status.PUBLISHED).order_by("starts_at")
                .values_list("starts_at", flat=True)) == added
    assert series.occurrences.filter(status=Event.Status.CANCELLED).count() == 3
    notify.assert_called_once_with(rows[0], "cancelled")


def test_draft_idempotency_is_scoped_to_actor_and_host():
    space = checkin_helpers.make_space("fx-f-draft")
    other = checkin_helpers.make_space("fx-f-draft-other")
    actor = checkin_helpers.make_staff(space)
    grant(actor, other)
    second = checkin_helpers.make_staff(space, "second")
    client = checkin_helpers.client_for(actor)
    start = timezone.now() + timedelta(days=2)
    payload = {"title": "First draft", "starts_at": start.isoformat(),
               "ends_at": (start + timedelta(hours=2)).isoformat()}
    key = str(uuid4())
    url = reverse("admin-event-list-create", args=[space.pk])

    def post(who, target=url, body=payload):
        return who.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key)

    created = post(client)
    assert created.status_code == 201, created.data
    retry = post(client)
    assert retry.status_code == 201
    assert retry.data["id"] == created.data["id"]
    conflict = post(client, body={**payload, "title": "Changed"})
    assert (conflict.status_code, conflict.data["code"]) == (409, "idempotency_key_reused")
    by_second_actor = post(checkin_helpers.client_for(second))
    by_other_host = post(client, reverse("admin-event-list-create", args=[other.pk]))
    assert by_second_actor.status_code == by_other_host.status_code == 201
    ids = [created.data["id"], by_second_actor.data["id"], by_other_host.data["id"]]
    assert len(set(ids)) == Event.objects.filter(status=Event.Status.DRAFT, pk__in=ids).count() == 3
    assert AuditLog.objects.filter(action="event.created", makerspace_id__in=[space.pk, other.pk]).count() == 3
    receipt = AuditLog.objects.get(action="event.created", target_id=str(created.data["id"]))
    assert key not in str(receipt.meta) and payload["title"] not in str(receipt.meta)


@pytest.fixture
def checkin_setup(settings):
    settings.EVENT_STATION_PIN_PEPPER = Fernet.generate_key().decode("ascii")
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.CORS_ALLOWED_ORIGINS = [STATION_HEADERS["HTTP_ORIGIN"]]
    cache.clear()
    space = checkin_helpers.make_space("fx-f-station")
    space.enabled_features = [*space.enabled_features, "events.offline_checkin"]
    space.save(update_fields=["enabled_features"])
    start = timezone.now() - timedelta(minutes=15)
    event = checkin_helpers.make_event(space, starts_at=start)
    actor = checkin_helpers.make_staff(space)
    registration = checkin_helpers.register(event, checkin_helpers.make_member(space))
    yield event, actor, registration
    cache.clear()


def station_client(event, actor):
    rotation = checkin_helpers.client_for(actor).post(
        reverse("admin-event-check-in-station-rotate", args=[event.pk]), {}, format="json",
    )
    assert rotation.status_code == 200, rotation.data
    token = rotation.data["public_token"]
    url = reverse("event-check-in-station-session", args=[token])
    client = APIClient()
    login = client.post(url, {"pin": rotation.data["pin"]}, format="json", **STATION_HEADERS)
    assert login.status_code == 204
    return client, token, url


def test_station_logout_revokes_copied_cookie_for_reads_and_sync(checkin_setup):
    event, actor, registration = checkin_setup
    client, token, url = station_client(event, actor)
    copied = APIClient()
    cookie = client.cookies[STATION_COOKIE_NAME].value
    copied.cookies[STATION_COOKIE_NAME] = cookie
    roster_url = reverse("event-check-in-station-roster", args=[token])
    roster = copied.get(roster_url, **STATION_HEADERS)
    assert roster.status_code == 200
    denied = client.delete(url, HTTP_ORIGIN="https://other.example", HTTP_X_STATION_CSRF="present")
    assert (denied.status_code, denied.data["code"]) == (403, "permission_denied")
    assert copied.get(roster_url, **STATION_HEADERS).status_code == 200

    ended = client.delete(url, **STATION_HEADERS)
    assert ended.status_code == 204
    assert ended.cookies[STATION_COOKIE_NAME]["max-age"] == 0
    read = copied.get(roster_url, **STATION_HEADERS)
    sync = copied.post(
        reverse("event-check-in-station-sync", args=[token]),
        sync_body(roster.data, registration, timezone.now()), format="json", **STATION_HEADERS,
    )
    assert (read.status_code, read.data["code"]) == (403, "permission_denied")
    assert (sync.status_code, sync.data["code"]) == (403, "permission_denied")
    assert not EventCheckInEvent.objects.filter(registration=registration).exists()
    assert copied.delete(url, **STATION_HEADERS).status_code == 204
    audit = AuditLog.objects.get(action="event.station_session_ended", target_id=str(event.pk))
    assert audit.actor_id is None
    assert audit.meta["session_id"] == read_station_cookie(cookie)["session_id"]
    assert StationSessionRevocation.objects.filter(pk=audit.meta["session_id"]).exists()


def test_expired_station_logout_just_clears_cookie(checkin_setup, monkeypatch):
    event, actor, _ = checkin_setup
    client, _, url = station_client(event, actor)
    expiry = datetime.fromisoformat(read_station_cookie(client.cookies[STATION_COOKIE_NAME].value)["expires_at"])
    monkeypatch.setattr(timezone, "now", lambda: expiry + timedelta(seconds=1))
    response = client.delete(url, **STATION_HEADERS)
    assert response.status_code == 204
    assert response.cookies[STATION_COOKIE_NAME]["max-age"] == 0
    assert not StationSessionRevocation.objects.exists()
    assert not AuditLog.objects.filter(action="event.station_session_ended").exists()


def sync_body(roster, registration, reported):
    return {"lease_token": roster["lease_token"], "operations": [{
        "operation_id": str(uuid4()), "checkin_token": str(registration.checkin_token),
        "reported_occurred_at": reported.isoformat(),
    }]}


def test_offline_lease_rejects_preissue_scan_and_rescheduled_event(checkin_setup):
    event, actor, registration = checkin_setup
    client = checkin_helpers.client_for(actor)
    roster = client.get(reverse("admin-event-check-in-offline-roster", args=[event.pk]))
    assert roster.status_code == 200
    issued = datetime.fromisoformat(roster.data["issued_at"])
    url = reverse("admin-event-check-in-offline-sync", args=[event.pk])
    early = client.post(url, sync_body(roster.data, registration, issued - timedelta(seconds=1)), format="json")
    assert early.status_code == 200
    assert early.data["results"][0]["outcome"] == "outside_window"
    assert not EventCheckInEvent.objects.filter(registration=registration).exists()

    services.update_event(event, actor=actor, starts_at=event.starts_at + timedelta(days=2),
                          ends_at=event.ends_at + timedelta(days=2))
    stale = client.post(url, sync_body(roster.data, registration, issued), format="json")
    assert (stale.status_code, stale.data["code"]) == (409, "checkin_lease_window_changed")
    assert not EventCheckInEvent.objects.filter(registration=registration).exists()
    registration.refresh_from_db()
    assert registration.status == EventRegistration.Status.REGISTERED


def test_partner_list_batches_only_the_callers_current_registration_status():
    host = collab_helpers.make_space("fx-f-host")
    partner = collab_helpers.make_space("fx-f-partner")
    member = collab_helpers.make_member(partner)
    other = collab_helpers.make_member(partner, "other")
    events = [collab_helpers.make_event(host, title=status) for status in (
        "registered", "waitlisted", "pending_approval", "rejected", "cancelled", "unregistered",
    )]
    for event in events:
        collab_helpers.collaborate(event, partner)
        if event.title != "unregistered":
            checkin_helpers.register(event, member, status=event.title)
        checkin_helpers.register(event, other)
    client = collab_helpers.client_for(member)
    url = reverse("member-collaborative-events", args=[partner.pk])
    with CaptureQueriesContext(connection) as captured:
        response = client.get(url)
    assert response.status_code == 200, response.data
    assert {row["id"]: row["my_registration_status"] for row in response.data} == {
        event.pk: None if event.title in ("cancelled", "unregistered") else event.title for event in events
    }
    table = EventRegistration._meta.db_table
    assert sum(f'FROM "{table}" WHERE' in query["sql"] for query in captured) == 1
