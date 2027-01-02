"""unit-scope-wider-4 F1 (decision 2301): a booking broadcast from unit-limited staff reaches their own unit only."""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.rbac import Action
from apps.bookings import broadcasts
from apps.bookings.models import BookingBroadcast
from tests.admin_api.test_member_scope_b15 import World
from tests.admin_api.unit_scope_3_support import forbids
from tests.bookings.bk_d_helpers import reserve
from tests.bookings.staff_grant_helpers import client_for
from tests.machines.certification_helpers import _bookable


def test_the_audience_is_narrowed_by_its_author(monkeypatch):
    asked = []
    monkeypatch.setattr(broadcasts, "narrow_user_queryset",
                        lambda rows, *rule: asked.append(rule) or rows)
    now = timezone.now()
    author = User(pk=3)
    campaign = NS(space_id=5, makerspace_id=7, statuses=["confirmed"], window_start=now,
                  window_end=now + timedelta(days=1), created_by_id=3, created_by=author)
    broadcasts.bookings(campaign)
    assert asked == [(author, 7, "member_id", Action.MANAGE_BOOKINGS)]
    broadcasts.bookings(NS(**{**vars(campaign), "created_by_id": None, "created_by": None}))
    assert len(asked) == 1


@pytest.mark.django_db(transaction=True)
def test_each_campaign_reaches_the_authors_people(monkeypatch):
    monkeypatch.setattr("apps.bookings.services_broadcasts.enqueue", lambda *_args: None)
    world = World("w4f1")
    space = world.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"bookings", "notifications", "email"})
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.broadcasts"})
    space.booking_requester_notifications_enabled = True
    space.save(update_fields=["enabled_modules", "enabled_features", "booking_requester_notifications_enabled"])
    room = _bookable(space)
    for hours, member in ((20, world.near), (30, world.far)):
        reserve(room, member.user, timezone.now() + timedelta(hours=hours))
    lead, boss = client_for(world.lead), client_for(world.boss)
    body = {"subject": "Hi", "body": "Moved", "statuses": ["confirmed"], "window_start": timezone.now().isoformat(),
            "window_end": (timezone.now() + timedelta(days=5)).isoformat()}
    url = reverse("admin-booking-broadcasts", args=[room.pk])
    of_lead, of_boss = (client.post(url, body, format="json").json()["id"] for client in (lead, boss))

    def reached(pk):
        return set(broadcasts.recipients(BookingBroadcast.objects.get(pk=pk)).values_list("pk", flat=True))

    assert reached(of_lead) == {world.near.user_id}
    assert reached(of_boss) == {world.near.user_id, world.far.user_id}
    assert broadcasts.eligible(BookingBroadcast.objects.get(pk=of_lead), world.far.user) is False

    def queue(client, pk):
        return client.post(reverse("admin-booking-broadcast-queue", args=[room.pk, pk]), {}, format="json")

    assert forbids(queue(lead, of_boss))
    assert BookingBroadcast.objects.get(pk=of_boss).status == "draft"
    assert queue(lead, of_lead).status_code == 200 and queue(boss, of_boss).status_code == 200
