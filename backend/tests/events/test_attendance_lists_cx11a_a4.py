"""A4 member attendance and custom desk scans retain exact effects and audited undo."""
from uuid import uuid4

import base64

import pytest
from django.apps import apps

from tests.events.route_support_cx11a_a4 import audit, event_outsider, exact, off_restore, send
from tests.events.checkin_helpers import make_member
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
A = "events-programme-admin-"


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.checkin_lists"])
def test_checkin_reorder_scan_and_undo_keep_append_only_scan_and_refuse_replay_off(native, key):
    space, client, foreign, rows = world(native)
    event, listing, registration = rows["event"], rows["checkin_list"], rows["registration"]
    type(listing).objects.filter(pk=listing.pk).update(after_entry=False)
    args = {"pk": event.pk, "list_id": listing.pk}
    reorder = {"ordered_ids": [listing.pk]}
    data = exact(send(client, A + "checkin-list-reorder", {"pk": event.pk}, reorder))
    assert [(r["id"], r["position"]) for r in data] == [(listing.pk, 1)]
    audit(space, "event.checkin_list.reordered", event)
    body = {"operation_id": str(uuid4()), "registration_id": registration.pk}
    scanned = exact(send(client, A + "checkin-list-scan", args, body), 201)
    scan = apps.get_model("events", "EventCheckInListScan").objects.get(pk=scanned["scan_id"])
    assert (scan.checkin_list_id, scan.registration_id, scan.undone_at) == (listing.pk, registration.pk, None)
    assert (scanned["allowed"], scanned["used"]) == (1, 1)
    audit(space, "event.checkin_list.scanned", scan)
    undo_args = {**args, "scan_id": scan.pk}
    undone = exact(send(client, A + "checkin-list-scan-undo", undo_args))
    assert undone["used"] == 0
    scan.refresh_from_db()
    assert scan.undone_at is not None
    audit(space, "event.checkin_list.scan_undone", scan)
    registration.refresh_from_db()
    assert registration.status == "registered"  # custom collection never records attendance
    calls = [("checkin-list-reorder", {"pk": event.pk}, reorder),
             ("checkin-list-scan", args, body), ("checkin-list-scan-undo", undo_args, {})]
    def outsider():
        for name, kwargs, data in calls:
            event_outsider(foreign, native, A + name, kwargs, data)  # 506/494/524
    def restored():
        exact(send(client, A + "checkin-list-reorder", {"pk": event.pk}, reorder))
        assert exact(send(client, A + "checkin-list-scan", args, body), 201)["scan_id"] == scan.pk
        fresh_scan = exact(send(client, A + "checkin-list-scan", args, body, fresh=True), 201)
        new_args = {**args, "scan_id": fresh_scan["scan_id"]}
        assert exact(send(client, A + "checkin-list-scan-undo", new_args))["scan_id"] == fresh_scan["scan_id"]
        audit(space, "event.checkin_list.scanned", scan)
        audit(space, "event.checkin_list.scan_undone", scan)
    off_restore(space, key, [lambda fresh, n=n, a=a, b=b: send(client, A + n, a, b, fresh=fresh)
        for n, a, b in calls], off=(404, "module_disabled" if key == "events" else "not_found"),
        outsider=outsider, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.attendance_confirmation"])
def test_member_attendance_own_reply_is_retained_and_hidden_from_peer(native, key):
    space, staff, _, rows = world(native)
    event, registration = rows["event"], rows["registration"]
    settings = apps.get_model("events", "EventParticipationSettings").for_event(event)
    settings.attendance_free_on_no = False
    settings.save()
    exact(send(staff, A + "attendance-confirmation", {"pk": event.pk}, {"kind": "confirmation"}), 201)
    reply = apps.get_model("events", "EventAttendanceReply").objects.get(registration=registration)
    client = member_client(rows["membership"].user, native)
    peer = member_client(make_member(space, username="a4-attendance-peer"), native)
    name, args, body = "events-programme-member-attendance", {"pk": event.pk}, {"answer": "yes", "note": "A4 attending"}
    data = exact(send(client, name, args, body))
    assert (data["registration_id"], data["answer"], data["note"]) == (registration.pk, "yes", "A4 attending")
    reply.refresh_from_db()
    assert reply.answer == "yes" and reply.replied_at is not None
    audit(space, "event.attendance.replied", registration)
    def outsider():
        # 520: peer has no addressed reply; every switch state conceals it.
        for method in ("get", "post"):
            with no_domain_writes():
                exact(send(peer, name, args, body, method), 404, "not_found")
    def restored():
        assert exact(send(client, name, args, method="get"))["answer"] == "yes"
        result = exact(send(client, name, args, {"answer": "no", "note": "Changed plans"}))
        assert (result["answer"], result["effect"]) == ("no", "none")
        registration.refresh_from_db()
        assert registration.status == "registered"  # consumer proof: free-on-no policy is off
    off_restore(space, key, [lambda fresh: send(client, name, args, body),
        lambda fresh: send(client, name, args, method="get")], outsider=outsider, restored=restored)


@pytest.mark.parametrize("native", [False, True])
def test_reaccept_registration_is_a_core_events_transition_with_retained_audit(native):
    space, client, foreign, rows = world(native)
    from tests.events.ticketing_helpers import open_event
    event = open_event(space)
    registration = type(rows["registration"]).objects.create(event=event, member=rows["membership"].user,
        name="Ordinary registrant", email=rows["membership"].user.email, phone="1234567890", status="rejected")
    args = {"pk": event.pk, "registration_id": registration.pk}
    name = A + "registration-reaccept"
    assert exact(send(client, name, args)) == {"id": registration.pk, "status": "registered", "payment_due": False}
    registration.refresh_from_db()
    assert (registration.status, registration.version) == ("registered", 2)
    audit(space, "event.registration_reaccepted", registration)
    def restored():
        type(registration).objects.filter(pk=registration.pk).update(status="rejected")
        assert exact(send(client, name, args))["status"] == "registered"
    off_restore(space, "events", [lambda fresh: send(client, name, args)],
        off=(404, "module_disabled"),
        outsider=lambda: event_outsider(foreign, native, name, args), restored=restored)
