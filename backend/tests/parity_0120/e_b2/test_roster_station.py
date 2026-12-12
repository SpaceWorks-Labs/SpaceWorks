"""The offline roster's badge data and v2 rows, the offline sync of SWEC2 codes and receipts, and the PIN station."""
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.events.checkin_roster import minimum_roster
from apps.events.models import EventBadgePrint, EventRegistration
from apps.events.services_checkin_roster import issue_roster
from apps.events.services_checkin_sync import synchronize
from tests.parity_0120.e_b2.helpers import FEATURES, issue_cards, live_event, publish_badge, register
from tests.events.admitted_setup_r41_cx11a import admitted
from tests.events.test_event_checkin_station import station_settings  # noqa: F401

pytestmark = pytest.mark.django_db


def _roster(event, actor, v2=False):
    """`minimum_roster` is an events-private strict entry: it reads names under a live admission (decision 591(g)).

    A v2 code is decrypted from the event's prepared credentials, prepared inside that admission."""
    from apps.events.credentials.preparation import prepare_event_credentials
    with admitted(event, actor, command="services_checkin_roster.issue_roster", permission="check_in"):
        if not v2:
            return minimum_roster(event)
        with prepare_event_credentials([event.pk]):
            return minimum_roster(event)


def _roster_world(slug, features=FEATURES, **settings):
    space, event, sm = live_event(slug, features)
    publish_badge(space, event, sm, **settings)
    _user, registration = register(space, event, "ada")
    registration.custom_answers = {"company": "Acme", "diet": "vegan"}
    registration.save()
    issue_cards(event)
    return space, event, sm, registration


def test_the_roster_has_no_badge_fields_while_the_desk_switch_is_off():
    features = tuple(feature for feature in FEATURES if feature != "events.badge_desk_print")
    _space, event, sm, _registration = _roster_world("e2-roster-off", features)
    row = _roster(event, sm)[0]
    assert set(row) == {"registration_id", "checkin_token", "name", "host_waiver_state"}


def test_the_roster_carries_only_what_the_design_prints_and_email_only_if_printed():
    _space, event, sm, registration = _roster_world(
        "e2-roster-on", showEmail=False, printFieldKeys=["registration:company"],
        printFieldLabels={"registration:company": "Company"})
    row = _roster(event, sm)[0]
    assert row["checkin_payload"] == str(registration.checkin_token)
    badge = row["badge"]
    assert badge["answers"] == {"field:company": "Acme"} and "email" not in badge
    assert badge["role"] == "attendee" and badge["card_id"]


def test_the_lease_response_carries_the_published_badge_per_role_and_logos():
    _space, event, sm, _registration = _roster_world("e2-lease")
    payload = issue_roster(event, actor=sm, kind="staff")
    bundle = payload["badges"]
    assert set(bundle["roles"]) >= {"attendee", "crew", "organiser"}
    assert bundle["designs"][bundle["roles"]["attendee"]]["document"]["front"]["layers"]
    assert isinstance(bundle["logos"], dict)


def test_a_v2_registration_is_listed_with_its_live_code_and_syncs_offline(settings):
    from apps.events.credentials.workflow import issue_locked, prepare_issue
    from apps.events.credentials.boundary import event_command
    import base64
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()
    _space, event, sm, registration = _roster_world("e2-v2")
    EventRegistration.objects.filter(pk=registration.pk).update(credential_mode="v2")
    registration.refresh_from_db()
    from tests.events.admitted_setup_r41_cx11a import admitted
    # Prepared before the event transaction, as the real command does; the private engine needs live admission.
    with admitted(event, sm, command="credentials.workflow.command", permission="check_in"):
        material = prepare_issue(event.pk, registration.pk)
    with event_command(event.pk, actor=sm, permission="check_in", account_ids=(registration.member_id,)) as (locked, actor):
        registration.event = locked
        issue_locked(locked, registration, actor=actor, prepared=material)
    row = _roster(event, sm, v2=True)[0]
    assert row["checkin_token"].startswith("SWEC2.") and row["checkin_token"] == row["checkin_payload"]
    from apps.events.services_checkin_sync import validated_lease
    roster = issue_roster(event, actor=sm, kind="staff")
    lease = validated_lease(roster["lease_token"], event, kind="staff", actor=sm)
    result = synchronize(event, [{"operation_id": uuid4(), "checkin_token": row["checkin_token"],
                                  "reported_occurred_at": timezone.now()}],
                         lease=lease, actor=sm, source="offline_sync", session_id=lease["lease_id"])
    assert result["results"][0]["outcome"] in ("applied", "outside_window")


def test_offline_receipts_ride_the_sync_batch_and_are_counted_when_they_sync():
    _space, event, sm, registration = _roster_world("e2-offline")
    from apps.events.services_checkin_sync import validated_lease
    payload = issue_roster(event, actor=sm, kind="staff")
    lease = validated_lease(payload["lease_token"], event, kind="staff", actor=sm)
    receipt = {"operation_id": uuid4(), "registration_id": registration.pk, "stock": "a6-portrait", "role": "attendee"}
    from django.urls import reverse
    from tests.modules.switch_matrix_object_helpers import client_for, response_pair
    assert lease["lease_id"] == payload["lease_id"]
    response = client_for(sm, event.makerspace, False).post(
        reverse("admin-event-check-in-offline-sync", kwargs={"pk": event.pk}),
        {"lease_token": payload["lease_token"], "operations": [{"operation_id": str(uuid4()),
         "checkin_token": str(uuid4()), "reported_occurred_at": timezone.now().isoformat()}],
         "badge_receipts": [{**receipt, "operation_id": str(receipt["operation_id"])}]}, format="json")
    assert response_pair(response) == (200, None)
    result = response.data
    assert result["results"][0]["outcome"] == "invalid_token"
    assert result["badge_receipts"] == {"recorded": 1, "duplicates": 0}
    assert EventBadgePrint.objects.get(event=event).method == "offline"


def test_the_station_serves_the_badge_and_records_prints_as_station(station_settings):
    from django.urls import reverse
    from apps.events.services_station import STATION_COOKIE_NAME
    from tests.events.test_event_checkin_station import STATION_HEADERS, rotate_station, start_station
    from tests.modules.switch_matrix_object_helpers import response_pair
    _space, event, sm, registration = _roster_world("e2-station")
    credentials = rotate_station(event, sm)
    client, started = start_station(credentials)
    assert response_pair(started) == (204, None)
    assert client.cookies[STATION_COOKIE_NAME].value
    response = client.post(reverse("event-check-in-station-badge-receipts",
        kwargs={"public_token": credentials["public_token"]}),
        {"receipts": [{"operation_id": str(uuid4()), "registration_id": registration.pk}]},
        format="json", **STATION_HEADERS)
    assert response_pair(response) == (200, None)
    assert response.json() == {"recorded": 1, "duplicates": 0}
    recorded = response.json()["recorded"]
    assert recorded == 1 and EventBadgePrint.objects.get(event=event).method == "station"
