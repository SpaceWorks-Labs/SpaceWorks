"""CX9 WP2: lifecycle state table, replay and exact arrival/departure clocks."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.bookings.models_arrival import BookingCheckInEvent
from apps.bookings.models_departure import BookingDepartureEvent, BookingIssue
from apps.bookings.services_arrival import qr_value
from apps.payments.models import Payment
from tests.bookings.route_support_cx11b_g1 import Route, person_client, world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
STATES = ("pending", "confirmed", "rejected", "cancelled", "completed", "no_show")
ALLOWED = {"approve": {"pending"}, "reject": {"pending"}, "cancel": {"pending", "confirmed"},
           "complete": {"confirmed"}, "no-show": {"confirmed"}}
FORBIDDEN = [(verb, state) for verb, allowed in ALLOWED.items() for state in STATES if state not in allowed]


def action_body(verb):
    # views_admin_booking_actions: only reject/cancel accept a decision reason.
    return {"reason": "Unable to host"} if verb in {"reject", "cancel"} else {}


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in
            (Booking, BookingCheckInEvent, BookingDepartureEvent, BookingIssue, Payment, AuditLog)]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb,state", FORBIDDEN)
def test_every_forbidden_booking_transition_is_exact_and_attempts_no_write(native, verb, state):
    w = world(Route("admin-booking-" + verb), native)
    Booking.objects.filter(pk=w.booking.pk).update(status=state)
    before = snapshot()
    with no_domain_writes():
        response = command(w.client, w.route.name, "post", [w.booking.pk], action_body(verb))
    assert response_pair(response) == (409, "booking_status_conflict"), response.data
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb", ALLOWED)
def test_each_lifecycle_command_has_one_audit_and_a_refused_replay(native, verb, monkeypatch):
    w = world(Route("admin-booking-" + verb), native)
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    state = "pending" if verb in {"approve", "reject"} else "confirmed"
    # Approval needs a future window; completion and no-show need an ended one.
    start = now + timedelta(days=2) if verb == "approve" else now - timedelta(hours=2)
    Booking.objects.filter(pk=w.booking.pk).update(status=state, starts_at=start, ends_at=start + timedelta(hours=1))
    action = {"approve": "approved", "reject": "rejected", "cancel": "cancelled",
              "complete": "completed", "no-show": "no_show_marked"}[verb]
    response = command(w.client, w.route.name, "post", [w.booking.pk], action_body(verb))
    assert response_pair(response) == (200, None)
    w.booking.refresh_from_db()
    assert w.booking.status == ("no_show" if verb == "no-show" else {"approve": "confirmed", "reject": "rejected",
        "cancel": "cancelled", "complete": "completed"}[verb])
    assert AuditLog.objects.filter(makerspace=w.tenant, action="booking." + action).count() == 1
    before = snapshot()
    with no_domain_writes():
        replay = command(w.client, w.route.name, "post", [w.booking.pk], action_body(verb))
    assert response_pair(replay) == (409, "booking_status_conflict")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("position,allowed", [("before", False), ("open", True), ("end", True), ("after", False)])
def test_arrival_window_is_inclusive_and_duplicate_arrival_has_one_event(native, position, allowed, monkeypatch):
    w = world(Route("admin-booking-arrival-confirm"), native)
    now = timezone.now()
    start = {"before": now + timedelta(minutes=30, microseconds=1),
             "open": now + timedelta(minutes=30), "end": now - timedelta(hours=1),
             "after": now - timedelta(hours=1, microseconds=1)}[position]
    Booking.objects.filter(pk=w.booking.pk).update(starts_at=start, ends_at=start + timedelta(hours=1))
    w.booking.refresh_from_db()
    monkeypatch.setattr(timezone, "now", lambda: now)
    before = snapshot()
    response = command(w.client, w.route.name, "post", [w.room.pk], {"credential": qr_value(w.booking)})
    assert response_pair(response) == ((200, None) if allowed else (409, "arrival_window_closed"))
    if not allowed:
        assert snapshot() == before
        return
    w.booking.refresh_from_db()
    assert w.booking.arrived_at == now
    assert BookingCheckInEvent.objects.filter(booking=w.booking, action="arrived").count() == 1
    assert AuditLog.objects.filter(action="booking.arrival_confirmed", makerspace=w.tenant).count() == 1
    before = snapshot()
    replay = command(w.client, w.route.name, "post", [w.room.pk], {"credential": qr_value(w.booking)})
    assert response_pair(replay) == (200, None)
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("offset,allowed", [(-1, True), (0, True), (1, False)])
def test_owner_checkout_grace_closes_after_exactly_forty_eight_hours(native, offset, allowed, monkeypatch):
    w = world(Route("member-booking-checkout"), native)
    now = timezone.now()
    end = now - timedelta(hours=48, microseconds=offset)
    Booking.objects.filter(pk=w.booking.pk).update(starts_at=end - timedelta(hours=1), ends_at=end)
    w.booking.refresh_from_db()
    monkeypatch.setattr(timezone, "now", lambda: now)
    client = person_client(w.member, w.tenant, native)
    args = [w.tenant.slug, w.booking.public_token]
    body = {"outcome": "damaged", "remark": "Broken handle — مرحبا 🔧"}
    before = snapshot()
    response = command(client, w.route.name, "post", args, body)
    assert response_pair(response) == ((200, None) if allowed else (409, "departure_window_closed"))
    if not allowed:
        assert snapshot() == before
        return
    event = BookingDepartureEvent.objects.get(booking=w.booking)
    assert (event.outcome, event.remark, event.source, event.actor_id) == ("damaged", body["remark"], "member", w.member.pk)
    assert BookingIssue.objects.filter(booking=w.booking, departure=event).count() == 1
    assert AuditLog.objects.filter(action="booking.departure_recorded", makerspace=w.tenant).count() == 1
    before = snapshot()
    with no_domain_writes():
        replay = command(client, w.route.name, "post", args, {"outcome": "all_good", "remark": "Replace history"})
    assert response_pair(replay) == (409, "departure_recorded")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"])
def test_booking_approval_all_fixed_roles_have_exact_action_refusal_and_audit(native, role):
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_object_helpers import client_for
    w = world(Route("admin-booking-approve"), native)
    Booking.objects.filter(pk=w.booking.pk).update(status="pending")
    actor = staff_account(w.tenant, "wp2-booking-role-" + role, role)
    client = person_client(actor, w.tenant, native) if role == "member" else client_for(actor, w.tenant, native)
    allowed = role in {"space_manager", "booking_manager"}
    before = snapshot()
    response = command(client, w.route.name, "post", [w.booking.pk])
    assert response_pair(response) == ((200, None) if allowed else (403, "permission_denied")), response.data
    w.booking.refresh_from_db()
    assert w.booking.status == ("confirmed" if allowed else "pending")
    assert AuditLog.objects.filter(makerspace=w.tenant, action="booking.approved").count() == int(allowed)
    if not allowed:
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb", ["approve", "complete", "no-show"])
def test_empty_lifecycle_payload_rejects_a_reason_before_any_write(native, verb):
    w = world(Route("admin-booking-" + verb), native)
    before = snapshot()
    with no_domain_writes():
        response = command(w.client, w.route.name, "post", [w.booking.pk], {"reason": "Injected decision"})
    assert response.status_code == 400
    assert set(response.data) == {"reason"}
    assert response.data["reason"].code == "invalid"
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb", ["reject", "cancel"])
@pytest.mark.parametrize("excess", [0, 1], ids=["maximum", "maximum-plus-one"])
def test_decision_reason_exact_unicode_bound_and_retained_audit(native, verb, excess):
    w = world(Route("admin-booking-" + verb), native)
    Booking.objects.filter(pk=w.booking.pk).update(status="pending")
    reason = "\u092e" * (1000 + excess)
    before = snapshot()
    if excess:
        with no_domain_writes():
            response = command(w.client, w.route.name, "post", [w.booking.pk], {"reason": reason})
        assert response.status_code == 400
        assert set(response.data) == {"reason"}
        assert [error.code for error in response.data["reason"]] == ["max_length"]
        assert snapshot() == before
    else:
        response = command(w.client, w.route.name, "post", [w.booking.pk], {"reason": reason})
        assert response_pair(response) == (200, None)
        w.booking.refresh_from_db()
        assert (w.booking.status, w.booking.decision_reason) == (
            "rejected" if verb == "reject" else "cancelled", reason)
        action = "booking.rejected" if verb == "reject" else "booking.cancelled"
        assert AuditLog.objects.filter(makerspace=w.tenant, action=action).count() == 1
