"""screens-07 F15, database-free: a member's booking names the resource whose free times they may read."""
from types import SimpleNamespace
from uuid import UUID

from apps.bookings.serializers_member import MemberBookingSerializer

TOKEN = UUID("00000000-0000-4000-8000-000000000007")


def test_the_member_booking_carries_the_resource_token_read_only():
    field = MemberBookingSerializer().fields["space_token"]
    booking = SimpleNamespace(space=SimpleNamespace(public_token=TOKEN))
    assert field.read_only and field.to_representation(field.get_attribute(booking)) == str(TOKEN)
