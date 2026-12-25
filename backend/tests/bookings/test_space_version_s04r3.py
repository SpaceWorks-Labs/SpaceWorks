"""screens-04-r3: a room saved from an old page is refused, so a colleague's change is never overwritten unseen."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bookings.serializers_space_write import BookableSpaceWriteSerializer


def test_a_room_save_may_name_the_version_it_read():
    data = BookableSpaceWriteSerializer(data={"expected_updated_at": "2026-12-25T10:00:00.123456Z"}, partial=True)
    data.is_valid(raise_exception=True)
    assert data.validated_data["expected_updated_at"].microsecond == 123456


@pytest.mark.django_db
def test_a_room_saved_from_an_old_page_is_refused():
    from apps.accounts.models import User
    from apps.bookings.models import BookableSpace
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import l6_space, make_staff

    space = l6_space()
    space.enabled_modules = [*space.enabled_modules, "bookings"]
    space.save(update_fields=["enabled_modules"])
    staff = make_staff(space)
    room = BookableSpace.objects.create(makerspace=space, name="Studio", created_by=User.objects.get(pk=staff.pk))
    path = reverse("admin-bookable-space-detail", kwargs={"pk": room.pk})
    old = (room.updated_at - timedelta(minutes=1)).isoformat()
    refused = client_for(staff).patch(path, {"name": "Mine", "expected_updated_at": old}, format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "stale_version"
    room.refresh_from_db()
    assert room.name == "Studio" and room.updated_at <= timezone.now()
    saved = client_for(staff).patch(path, {"name": "Mine", "expected_updated_at": room.updated_at.isoformat()}, format="json")
    assert saved.status_code == 200 and saved.json()["name"] == "Mine"
