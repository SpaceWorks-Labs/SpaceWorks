"""Booking and room-copy commands retain the original scoped result."""
import json
from datetime import timedelta
from hashlib import sha256

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import live_space

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace, Booking
from apps.bookings.models_booking import BookingSubmission
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_bookings, pytest.mark.area_audit]
CASES = (
    "apps.bookings.views_admin_booking_list.SpaceBookingListView:POST",
    "apps.bookings.views_public.PublicBookingSubmissionView:POST",
    "apps.bookings.views_recurrence.StaffRecurringBookingView:POST",
    "apps.bookings.views_staff_tools.BookingCloneView:POST",
)
PUBLIC = "public-booking-submit"
STAFF = "admin-space-booking-list"
RECURRING = "admin-recurring-bookings"
CLONE = "admin-bookable-space-clone"


def booking_space():
    space = live_space("d02-room", {"bookings", "member_accounts", "membership"},
                       features={"bookings.clone", "bookings.recurring"})
    space.timezone = "UTC"
    space.save(update_fields=["timezone"])
    room = BookableSpace.objects.create(makerspace=space, name="D02 project room", is_public=True,
                                        approval_mode=BookableSpace.ApprovalMode.APPROVE)
    return space, room


def scoped_key(operation, actor, request):
    client_key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    return sha256(json.dumps([operation, actor.pk, client_key], separators=(",", ":")).encode()).hexdigest()


@pytest.mark.parametrize("route,operation,status", [
    (PUBLIC, "booking.public", 201), (STAFF, "booking.staff", 201), (RECURRING, "booking.recurrence", 200),
])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_booking_submission_replays_one_receipt_and_refuses_changed_time(route, operation, status, transport):
    space, room = booking_space()
    borrower = community_member(space, "borrower").user
    actor = borrower if route == PUBLIC else staff_account(space, "d02-booking-staff", "booking_manager")
    world = world_for(space, actor, room=room)
    selected = route != PUBLIC
    if transport == "native" and not selected:
        client = world.clients[transport]
        client.credentials(**{name: value for name, value in client._credentials.items()
                              if name != "HTTP_X_MAKERSPACE_ID"})
    args = [room.pk] if selected else [space.slug, room.public_token]
    path = reverse(route, args=args)
    start = (timezone.now() + timedelta(days=1)).replace(microsecond=0)
    end = start + timedelta(hours=1)
    values = {"starts_at": start.isoformat(), "ends_at": end.isoformat()}
    if selected:
        values["member_id"] = borrower.pk
    if route == RECURRING:
        values.update(count=2, interval_weeks=1)
    request = prepare_replay(world, path, transport=transport, values=values)
    request.telemetry = for_request(world, path, request.prepared.world.native_grant, selected=selected)
    changed = request.changed({"ends_at": (end + timedelta(minutes=15)).isoformat()})
    assert request.headers == changed.headers
    receipts = BookingSubmission.objects.filter(space=room)
    reservations = Booking.objects.filter(space=room)
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="booking.created")
    assert receipts.count() == reservations.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (status, None), first.data
    receipt = receipts.get()
    assert receipt.key == scoped_key(operation, actor, request)
    assert len(receipt.payload_digest) == 64
    count = 2 if route == RECURRING else 1
    bookings = list(reservations.order_by("starts_at"))
    assert [(row.member_id, row.status, row.starts_at, row.ends_at) for row in bookings] == [
        (borrower.pk, "pending", start + timedelta(weeks=i), end + timedelta(weeks=i)) for i in range(count)
    ]
    assert set(audits.values_list("target_id", flat=True)) == {str(row.pk) for row in bookings}
    if route == RECURRING:
        occurrences = first.data["occurrences"]
        assert len(occurrences) == len(receipt.result) == count
        for stored, returned in zip(receipt.result, occurrences, strict=True):
            assert stored.keys() == returned.keys()
            for field in ("starts_at", "ends_at"):
                assert parse_datetime(stored[field]) == parse_datetime(returned[field])
            for field in ("occurrence", "booking_id", "status", "detail"):
                assert stored[field] == returned[field]
        assert [(row["occurrence"], row["booking_id"], row["status"], row["detail"],
                 parse_datetime(row["starts_at"]), parse_datetime(row["ends_at"])) for row in occurrences] == [
            (i, booking.pk, "pending", "", booking.starts_at, booking.ends_at)
            for i, booking in enumerate(bookings, start=1)
        ]
    else:
        booking, = bookings
        assert receipt.result == {"booking_id": booking.pk}
        if route == PUBLIC:
            assert first.data == {"public_token": str(booking.public_token), "status": "pending",
                                  "confirmation_available": False, "amount_due": None, "currency": None,
                                  "pay_online": False}
        else:
            assert (first.data["id"], first.data["status"]) == (booking.pk, "pending")

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (status, None) and replay.data == first.data
    refused = changed.send()
    assert answer(refused) == (409, "idempotency_key_reused"), refused.data
    assert receipts.count() == 1 and reservations.count() == audits.count() == count
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_room_clone_replays_the_private_copy_and_refuses_changed_rule_selection(transport):
    space, source = booking_space()
    actor = staff_account(space, "d02-booking-cloner", "booking_manager")
    world = world_for(space, actor, room=source)
    path = reverse(CLONE, args=[source.pk])
    request = prepare_replay(world, path, transport=transport, values={"copy_booking_rules": False})
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    changed = request.changed({"copy_booking_rules": True})
    assert request.headers == changed.headers
    rooms = BookableSpace.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="booking.space_cloned")
    original = rooms.values().get()

    first = request.send()
    assert answer(first) == (201, None), first.data
    clone = rooms.exclude(pk=source.pk).get()
    assert (first.data["id"], first.data["is_public"], clone.name, clone.is_public, clone.created_by_id) == (
        clone.pk, False, f"{source.name} (copy)", False, actor.pk)
    assert clone.clone_key_fingerprint == scoped_key("booking.space_cloned", actor, request)
    assert len(clone.clone_payload_fingerprint) == 64
    audit = audits.get()
    assert (audit.target_id, audit.meta) == (str(clone.pk), {"source_space_id": source.pk, "copy_booking_rules": False})
    assert rooms.filter(pk=source.pk).values().get() == original

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    refused = changed.send()
    assert answer(refused) == (409, "idempotency_key_reused"), refused.data
    assert rooms.count() == 2 and audits.count() == 1
    unchanged(before)
