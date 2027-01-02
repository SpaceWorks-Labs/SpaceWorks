"""Room, window and organization facts shared by staff booking controls."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch04_bookings import new_house_booking, new_room


AVAILABILITY = ("admin-space-booking-availability", "GET")
READINESS = ("admin-space-booking-readiness", "GET")
CREATE = ("admin-space-booking-list", "POST")
QUOTE = ("admin-space-booking-quote", "POST")
ORG_CREATE = ("admin-space-organization-booking", "POST")
CHOICES = ("admin-space-organization-booking-choices", "GET")
CASES = {AVAILABILITY, READINESS, CREATE, QUOTE, ORG_CREATE, CHOICES}


def organization(world, person):
    # 1290 sweep: link the organization and give its booking contact both active memberships; backend/apps/bookings/views_organization_booking.py:64-79 and organization_booking.py:32-43
    from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership

    org = Organization.objects.create(name="D07 booking partner", slug=f"d07-partner-{uuid4().hex[:12]}")
    OrganizationMakerspace.objects.create(organization=org, makerspace=world.space,
                                          relationship="affiliate", created_by=world.actor)
    OrganizationMembership.objects.create(organization=org, user=person, created_by=world.actor)
    return org


def command(case, world):
    # 1290 sweep: use one real local room and an eligible member with an ordered booking window; backend/apps/bookings/views_admin_booking_create.py:39-48,75-84 and views_admin_booking_quote.py:34-61
    from django.utils import timezone
    from apps.bookings.staff_price_confirmation import preview
    from tests.rbac_f6_helpers import community_member

    room = new_room(world)
    starts = (timezone.now() + timedelta(days=2)).replace(second=0, microsecond=0)
    ends = starts + timedelta(hours=1)
    window = {"starts_at": starts.isoformat(), "ends_at": ends.isoformat()}
    bindings = {"pk": room.pk}
    if case == AVAILABILITY:
        booking = new_house_booking(world, room, starts)
        return bindings, None, window, (room, booking)
    person = community_member(world.space, f"d07-room-contact-{uuid4().hex[:8]}").user
    if case == READINESS:
        return bindings, None, {**window, "member_id": person.pk}, room
    if case in {QUOTE, CREATE}:
        quote = preview(room, person, starts, ends)
        body = {**window, "member_id": person.pk}
        if case == CREATE:
            body["price_confirmation"] = quote["price_confirmation"]
        return bindings, body, None, (room, person, quote)
    org = organization(world, person)
    body = {**window, "organization_id": org.pk, "contact_member_id": person.pk} if case == ORG_CREATE else None
    return bindings, body, None, (room, person, org)


def assert_control(case, prepared, response, witness):
    # 1290 sweep: verify the exact busy booking, price digest, contact or persisted booking facts; backend/apps/bookings/views_admin_booking_availability.py:104-109, views_organization_booking.py:64-104 and serializers_reservation.py:90-111
    from django.utils.dateparse import parse_datetime

    data = response.data
    if case == AVAILABILITY:
        room, booking = witness
        assert (data["space_id"], data["requested"]["conflict"]) == (room.pk, True)
        assert [row["booking_id"] for row in data["busy"]] == [booking.pk]
    elif case == READINESS:
        assert data["ready"] is True and data["maintenance_link"] is None
    elif case == QUOTE:
        _room, _person, quote = witness
        assert (data["charges"], data["price_confirmation"]) == (quote["charges"], quote["price_confirmation"])
    elif case == CHOICES:
        _room, person, org = witness
        row = next(row for row in data if row["organization_id"] == org.pk)
        assert row == {"organization_id": org.pk, "name": org.name, "contacts": [
            {"member_id": person.pk, "name": person.display_name or person.get_full_name() or person.username}]}
    else:
        room, person, extra = witness
        assert (data["space_id"], data["member_id"], data["status"], data["organization_name"]) == (
            room.pk, person.pk, "confirmed", extra.name if case == ORG_CREATE else None)
        for field in ("starts_at", "ends_at"):
            assert parse_datetime(data[field]) == parse_datetime(prepared.body[field])
