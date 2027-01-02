"""Round 7: desk check-in list scan keyed by (list, operation_id).

Decision 595(1): registration/token and override carry intent; changing that
intent under the same operation ID must refuse with 409 idempotency_conflict.
World and send helpers are the A4 attendance-list suite's (test_attendance_lists_cx11a_a4.py).
"""
import base64
from uuid import uuid4

import pytest
from django.apps import apps

from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.views_checkin_lists.CheckInListScanView:POST": ("same", "other-registration")}
NAME = "events-programme-admin-checkin-list-scan"


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


def _scanned():
    from tests.events.route_support_cx11a_a4 import send
    from tests.modules.test_switch_matrix_objects_ev_world import world
    space, client, _foreign, rows = world(False)
    event, listing, registration = rows["event"], rows["checkin_list"], rows["registration"]
    type(listing).objects.filter(pk=listing.pk).update(after_entry=False)
    args = {"pk": event.pk, "list_id": listing.pk}
    body = {"operation_id": str(uuid4()), "registration_id": registration.pk}
    first = send(client, NAME, args, body)
    assert first.status_code == 201, first.data
    scan = apps.get_model("events", "EventCheckInListScan").objects.get(pk=first.data["scan_id"])
    assert (scan.checkin_list_id, scan.registration_id, str(scan.operation_id)) == (
        listing.pk, registration.pk, body["operation_id"])
    assert (first.data["allowed"], first.data["used"], first.data["reason"]) == (1, 1, None)
    audits = apps.get_model("audit", "AuditLog").objects.filter(action="event.checkin_list.scanned",
                                                                  target_id=str(scan.pk))
    assert audits.count() == 1
    return client, args, body, first


def test_list_scan_retry_answers_the_stored_collection_without_writing():
    from tests.events.route_support_cx11a_a4 import send
    client, args, body, first = _scanned()
    before = effects()
    replay = send(client, NAME, args, body)
    with replay_assertion():
        assert (replay.status_code, replay.data) == (201, first.data)
        unchanged(before)


@pytest.mark.parametrize("intent", ["registration", "token", "override"])
def test_list_scan_changed_intent_is_a_typed_conflict_without_writing(intent):
    from tests.events.checkin_helpers import register
    from tests.events.route_support_cx11a_a4 import send
    client, args, body, first = _scanned()
    event = apps.get_model("events", "Event").objects.get(pk=args["pk"])
    other = register(event, email="d02-other-registration@example.test")
    assert other.event_id == event.pk and other.pk != body["registration_id"]
    # The second subject is a real confirmed registration, not an absent-ID probe.
    assert other.status == "registered"
    changes = {"registration": {"registration_id": other.pk},
               "token": {"token": str(other.checkin_token)},
               "override": {"override": True}}[intent]
    if intent == "token":
        body = {key: value for key, value in body.items() if key != "registration_id"}
    before = effects()
    changed = send(client, NAME, args, {**body, **changes})
    with replay_assertion():
        assert (changed.status_code, changed.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)


@pytest.mark.parametrize("later", ["another-collection", "undo"])
def test_list_scan_keeps_first_outcome_after_later_collection_changes(later):
    from apps.events import checkin_lists
    from tests.events.route_support_cx11a_a4 import send
    client, args, body, first = _scanned()
    scan = apps.get_model("events", "EventCheckInListScan").objects.get(pk=first.data["scan_id"])
    event = apps.get_model("events", "Event").objects.get(pk=args["pk"])
    if later == "another-collection":
        checkin_lists.update(event, actor=scan.actor, list_id=args["list_id"], data={"per_person": 2})
        second = send(client, NAME, args, {**body, "operation_id": str(uuid4())})
        assert (second.status_code, second.data.get("code")) == (201, None), second.data
        assert (second.data["allowed"], second.data["used"], second.data["reason"]) == (2, 2, None)
    else:
        checkin_lists.undo(event, actor=scan.actor, list_id=args["list_id"], scan_id=scan.pk)
        scan.refresh_from_db()
        assert scan.undone_at is not None
    before = effects()
    replay = send(client, NAME, args, body)
    assert (replay.status_code, replay.data) == (201, first.data)
    unchanged(before)
