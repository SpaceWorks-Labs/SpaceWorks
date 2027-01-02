from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bookings.models import Booking
from apps.presence.models import PresenceSession
from tests.groupings.test_groupings_scope import World
from tests.presence.test_presence_related_0120 import _get, _world
from tests.return_helpers import authenticated_client


@pytest.mark.django_db
def test_related_presence_matches_the_roster_member_scope():
    world = World()
    world.scope_lead(world.north)
    world.space.enabled_modules = sorted(set(world.space.enabled_modules) | {"presence"})
    world.space.save(update_fields=["enabled_modules"])
    now = timezone.now()
    for key in ("north_novice", "kochi_novice"):
        member = world.members[key]
        PresenceSession.objects.create(makerspace=world.space, account=member.user, membership=member,
                                       started_at=now, expires_at=now + timedelta(hours=1))
    client = authenticated_client(world.lead)

    def fetch(account_id):
        return client.get(reverse("admin-presence-related",
                                  kwargs={"makerspace_id": world.space.pk, "account_id": account_id}))

    allowed = fetch(world.members["north_novice"].user_id)
    assert allowed.status_code == 200, allowed.content
    outside = fetch(world.members["kochi_novice"].user_id)
    missing = fetch(world.members["kochi_novice"].user_id + 10_000)
    assert (outside.status_code, outside.json()["code"]) == (404, "not_found")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert outside.json() == missing.json()


@pytest.mark.django_db(transaction=True)
def test_related_presence_omits_an_old_booking_without_checkout():
    world, _, booking, _ = _world("audit-related-old")
    past = timezone.now() - timedelta(days=2)
    Booking.objects.filter(pk=booking.pk).update(
        starts_at=past, ends_at=past + timedelta(hours=1), arrived_at=past,
    )

    response = _get(world)

    assert response.status_code == 200, response.content
    assert response.json()["booking"] is None
