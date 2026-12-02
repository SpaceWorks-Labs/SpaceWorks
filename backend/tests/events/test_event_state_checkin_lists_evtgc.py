"""EVT-GAP-C: desk collection lists (create, reorder, scan, undo) by event state and by list state, exact codes.

`checkin_lists` reads the list's own state (open or archived) and the registration, never `Event.status`: a published, a
cancelled and a completed event take the same exact commands (decision 1172). An archived list is read-only: scanning it is
409 `list_archived`, and a reorder must name every OPEN list exactly once (400 `invalid_order`) while archived lists keep their place.
"""
import base64
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.route_support_cx11a_a4 import audit, exact, send
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
A = "events-programme-admin-"


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_checkin_list_create_reorder_scan_and_undo_apply_in_every_event_state(status):
    space, client, _foreign, rows = world(False)
    event, first, registration = rows["event"], rows["checkin_list"], rows["registration"]
    type(first).objects.filter(pk=first.pk).update(after_entry=False)
    event.status = status
    event.save(update_fields=["status"])
    args = {"pk": event.pk}
    created = exact(send(client, A + "checkin-lists", args, {"name": "EVTGC desk", "kind": "swag"}), 201)
    second = type(first).objects.get(pk=created["id"], event=event)
    assert (second.name, second.per_person, second.archived_at) == ("EVTGC desk", 1, None)
    audit(space, "event.checkin_list.created", second)
    ordered = exact(send(client, A + "checkin-list-reorder", args, {"ordered_ids": [second.pk, first.pk]}))
    assert [(r["id"], r["position"]) for r in ordered] == [(second.pk, 1), (first.pk, 2)]
    scan_args = {"pk": event.pk, "list_id": first.pk}
    scanned = exact(send(client, A + "checkin-list-scan", scan_args,
                         {"operation_id": str(uuid4()), "registration_id": registration.pk}), 201)
    assert (scanned["allowed"], scanned["used"]) == (1, 1)
    undone = exact(send(client, A + "checkin-list-scan-undo", {**scan_args, "scan_id": scanned["scan_id"]}))
    assert undone["used"] == 0
    # Archive the second list: scanning it is refused, and a reorder must name only the open list.
    type(first).objects.filter(pk=second.pk).update(archived_at=timezone.now())
    exact(send(client, A + "checkin-list-scan", {"pk": event.pk, "list_id": second.pk},
               {"operation_id": str(uuid4()), "registration_id": registration.pk}), 409, "list_archived")
    exact(send(client, A + "checkin-list-reorder", args, {"ordered_ids": [second.pk, first.pk]}), 400, "invalid_order")
    kept = exact(send(client, A + "checkin-list-reorder", args, {"ordered_ids": [first.pk]}))
    assert [(r["id"], r["position"]) for r in kept] == [(first.pk, 1)]
    assert apps.get_model("events", "EventCheckInListScan").objects.filter(
        checkin_list=second).count() == 0
