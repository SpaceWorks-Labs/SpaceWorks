"""Read-only invitation digests come from real issuance, never field sampling."""


def invite_row(model, world):
    from tests.census.adapters.d07_models import local_row

    label = model._meta.label
    if label == "makerspaces.MembershipInviteLink":
        from apps.makerspaces.membership_invite_links import create_link
        row, _code = create_link(world.actor, world.space, label="D07 real invitation")
    elif label == "events.EventStaffGrantInvite":
        from apps.events.models import Event
        from apps.events.services_staff_grants import create_invite
        row, _token = create_invite(local_row(Event, world), actor=world.actor,
                                   permissions=["edit_details"])
    else:
        assert label == "bookings.BookingSpaceStaffGrantInvite", label
        from apps.bookings.models import BookableSpace
        from apps.bookings.services_staff_grants import create_invite
        row, _token = create_invite(local_row(BookableSpace, world), actor=world.actor,
                                   permissions=["edit_details"])
    return row
