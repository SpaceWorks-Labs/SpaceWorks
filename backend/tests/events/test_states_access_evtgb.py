"""EVT-GAP-B states cells for the invite and allowlist routes (decisions 1123, 1150).

`create_invite`, `revoke_invite`, `series_invites.add` and `.revoke` never read the event or series status, so a
terminal object still takes allowlist changes (read from code, no gate). Revoking is idempotent: the first
revoke stamps `revoked_at` and the second returns the same stamp without another audit row.
"""
from datetime import time

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import Event, EventInvite, EventSeries
from apps.makerspaces.capabilities import FEATURE_DEFINITIONS
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.ticketing_helpers import open_event

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]
FEATURES = sorted({d.key for d in FEATURE_DEFINITIONS if d.key.startswith(("events.", "charges."))})


def _world(status, tag):
    space = l6_space(f"evtgb-acc-{tag}-{status}", features=FEATURES)
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(status=status)
    series = EventSeries.objects.create(
        makerspace=space, title="S", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, status=status)
    return client_for(make_staff(space)), event, series


@pytest.mark.parametrize("status", STATES)
def test_event_invite_create_then_revoke_twice_in_every_event_state(status):
    c, event, _series = _world(status, "inv")
    created = c.post(reverse("admin-event-invites", args=[event.pk]), {"max_uses": 2}, format="json")
    assert created.status_code == 201 and created.data["max_uses"] == 2 and created.data["code"] and created.data["revoked_at"] is None
    invite = EventInvite.objects.get(event=event)
    url = reverse("admin-event-invite-revoke", args=[invite.pk])
    first = c.post(url, {}, format="json")
    assert first.status_code == 200 and first.data["revoked_at"] is not None
    second = c.post(url, {}, format="json")
    assert second.status_code == 200 and second.data["revoked_at"] == first.data["revoked_at"]
    assert AuditLog.objects.filter(action="event.invite_revoked", target_id=str(invite.pk)).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_series_allowlist_add_skip_duplicate_and_revoke_in_every_series_state(status):
    c, _event, series = _world(status, "ser")
    url = reverse("admin-event-series-invites", args=[series.pk])
    first = c.post(url, {"emails": ["a@example.test", "b@example.test"]}, format="json")
    assert first.status_code == 201 and len(first.data["created"]) == 2 and first.data["skipped"] == 0
    again = c.post(url, {"emails": ["A@example.test"]}, format="json")
    assert again.status_code == 201 and again.data["created"] == [] and again.data["skipped"] == 1
    entry = EventInvite.objects.filter(series=series).order_by("pk").first()
    revoke = reverse("admin-event-series-invite-revoke", args=[entry.pk])
    one = c.post(revoke, {}, format="json")
    assert one.status_code == 200 and one.data["revoked_at"] is not None
    assert c.post(revoke, {}, format="json").data["revoked_at"] == one.data["revoked_at"]
    assert c.post(url, {"emails": ["a@example.test"]}, format="json").data["skipped"] == 0  # a revoked entry no longer counts as live


@pytest.mark.parametrize("status", STATES)
def test_organizers_replace_and_clear_in_every_event_state(status):
    from apps.events.models import EventOrganizer
    from apps.organizations.models import Organization, OrganizationMembership
    space = l6_space(f"evtgb-org-{status}", features=FEATURES)
    staff = make_staff(space)
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(status=status)
    org = Organization.objects.create(name=f"Guild {status}", slug=f"guild-{status}")
    OrganizationMembership.objects.create(organization=org, user=staff)
    c, url = client_for(staff), reverse("admin-event-organizers", args=[event.pk])
    assigned = c.put(url, {"organization_ids": [org.pk]}, format="json")
    assert assigned.status_code == 200
    assert assigned.data["organizers"] == [{"id": org.pk, "slug": org.slug, "name": org.name}]
    assert EventOrganizer.objects.filter(event=event, organization=org).count() == 1
    cleared = c.put(url, {"organization_ids": []}, format="json")
    assert cleared.status_code == 200 and cleared.data["organizers"] == []
    assert not EventOrganizer.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", ["draft", "completed", "cancelled"])
def test_short_link_is_refused_for_every_event_that_is_not_published(status):
    """`short_links._require`: only a published event resolves, so no code is minted for any other status."""
    import json
    from apps.events.models_short_links import EventShortLink
    c, event, _series = _world(status, "sl")
    for route, body in (("admin-event-short-link", {}), ("admin-event-short-link-regenerate", {"confirm": True})):
        response = c.post(reverse(route, args=[event.pk]), body, format="json")
        assert response.status_code == 400, (route, response.data)
        assert "Publish the event before making a short link." in json.dumps(response.data), (route, response.data)
    assert not EventShortLink.objects.filter(event=event).exists()


def test_short_link_create_is_idempotent_and_regenerate_retires_the_old_code():
    from apps.events.models_short_links import EventShortLink
    c, event, _series = _world("published", "sl-live")
    url = reverse("admin-event-short-link", args=[event.pk])
    first = c.post(url, {}, format="json")
    assert first.status_code == 201 and first.data["code"]
    again = c.post(url, {}, format="json")
    assert again.status_code == 200 and again.data["code"] == first.data["code"]
    new = c.post(reverse("admin-event-short-link-regenerate", args=[event.pk]), {"confirm": True}, format="json")
    assert new.status_code == 200 and new.data["code"] != first.data["code"]
    live = EventShortLink.objects.filter(event=event, retired_at__isnull=True)
    assert [row.code for row in live] == [new.data["code"]]
    assert EventShortLink.objects.get(code=first.data["code"]).retired_at is not None


@pytest.mark.parametrize("status", STATES)
def test_speaker_invite_then_remove_twice_in_every_event_state(status):
    """No gate on the event status: an invitation is minted and withdrawn; the second removal is idempotent."""
    from apps.events.speaker_identity_models import EventSpeaker
    c, event, _series = _world(status, "spk")
    invited = c.post(reverse("admin-event-speaker-invite", args=[event.pk]), {"display_name": "Ada"}, format="json")
    assert invited.status_code == 201 and "/speaker-claim#token=" in invited.data["claim_url"]
    assert (invited.data["speaker"]["display_name"], invited.data["speaker"]["status"]) == ("Ada", "invited")
    row = EventSpeaker.objects.get(event=event)
    url = reverse("admin-event-speaker-remove", args=[row.pk])
    first = c.post(url, {}, format="json")
    assert first.status_code == 200 and first.data["status"] == "removed"
    row.refresh_from_db()
    stamp = row.removed_at
    assert c.post(url, {}, format="json").status_code == 200
    row.refresh_from_db()
    assert row.removed_at == stamp
