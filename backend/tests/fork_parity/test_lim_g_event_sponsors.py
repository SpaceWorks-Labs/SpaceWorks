"""Sponsors use event authority, scoped tracks and the programme command ledger."""

from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.contributions.models_roles import EventSponsor, EventSponsorTrack
from apps.events.judging.models_definitions import HackathonPrize, HackathonTrack
from apps.payments.donations.models_sponsors import Sponsor, SponsorEventLink
from tests.accounts.account_factories import make_staff as make_role_staff
from tests.events.checkin_helpers import client_for, make_event, make_space, make_staff

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def world():
    space = make_space("lim-g-sponsors")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space)
    return space, manager, make_event(space)


def route(event, sponsor_id=None):
    name = "events-programme-admin-sponsors-list"
    kwargs = {"pk": event.pk}
    if sponsor_id is not None:
        name = "events-programme-admin-sponsors-detail"
        kwargs["sponsor_id"] = sponsor_id
    return reverse(name, kwargs=kwargs)


def command(client, method, url, version, *, key=None, **fields):
    key = key or str(uuid4())
    if method == "delete":
        return client.delete(f"{url}?expected_version={version}", HTTP_IDEMPOTENCY_KEY=key)
    return getattr(client, method)(url, {"operation_id": key, "expected_version": version, **fields},
                                   format="json", HTTP_IDEMPOTENCY_KEY=key)


def pair(response):
    return response.status_code, (response.data or {}).get("code")


def test_sponsor_crud_replays_commands_and_audits_every_write(world):
    space, manager, event = world
    client = client_for(manager)
    track = HackathonTrack.objects.create(event=event, name="Build")
    key = str(uuid4())
    created = command(client, "post", route(event), 0, key=key, label="Workshop sponsor", track_ids=[track.pk])
    assert pair(created) == (201, None)
    replay = command(client, "post", route(event), 0, key=key, label="Workshop sponsor", track_ids=[track.pk])
    assert pair(replay) == (201, None)
    assert replay.data == created.data
    sid = created.data["id"]
    assert created.data == {"id": sid, "event_id": event.pk, "version": 1, "label": "Workshop sponsor",
                            "active": True, "track_ids": [track.pk]}
    listed = client.get(route(event))
    assert pair(listed) == (200, None)
    assert listed.data["results"] == [created.data]

    updated = command(client, "patch", route(event, sid), 1, label="New sponsor name", active=False, track_ids=[])
    assert pair(updated) == (200, None)
    assert (updated.data["label"], updated.data["active"], updated.data["version"], updated.data["track_ids"]) == (
        "New sponsor name", False, 2, [],
    )
    stale = command(client, "patch", route(event, sid), 1, active=True)
    assert pair(stale) == (409, "stale_version")
    assert pair(client.delete(route(event, sid))) == (400, "invalid_input")
    assert pair(command(client, "delete", route(event, sid), 1)) == (409, "stale_version")
    assert not EventSponsorTrack.objects.filter(sponsor_id=sid).exists()
    delete_key = str(uuid4())
    assert pair(command(client, "delete", route(event, sid), 2, key=delete_key)) == (204, None)
    assert pair(command(client, "delete", route(event, sid), 2, key=delete_key)) == (204, None)
    assert pair(client.get(route(event, sid))) == (404, "not_found")
    assert not EventSponsor.objects.filter(pk=sid).exists()
    assert list(AuditLog.objects.filter(makerspace=space, actor=manager, action__startswith="event.programme.sponsor_")
                .order_by("pk").values_list("action", flat=True)) == [
        "event.programme.sponsor_created", "event.programme.sponsor_updated", "event.programme.sponsor_deleted",
    ]


def test_sponsor_permission_event_binding_and_protected_history(world):
    space, manager, event = world
    client = client_for(manager)
    other_event = make_event(space, "Another event")
    other_track = HackathonTrack.objects.create(event=other_event, name="Elsewhere")
    assert pair(command(client, "post", route(event), 0, label="Wrong track",
                        track_ids=[other_track.pk])) == (400, "invalid_input")
    local = make_role_staff(space, username="lim-g-inventory", role_slug="inventory_manager")
    assert pair(command(client_for(local), "post", route(event), 0, label="Denied")) == (403, "permission_denied")
    other_space = make_space("lim-g-foreign-sponsors")
    assert pair(command(client_for(make_staff(other_space)), "post", route(event), 0, label="Denied")) == (404, "not_found")

    sponsor = EventSponsor.objects.create(event=event, makerspace=space, label="Prize sponsor")
    assert pair(command(client, "patch", route(other_event, sponsor.pk), 1, active=False)) == (404, "not_found")
    HackathonPrize.objects.create(event=event, sponsor=sponsor, name="Prize")
    assert pair(command(client, "delete", route(event, sponsor.pk), 1)) == (409, "sponsor_in_use")
    assert EventSponsor.objects.filter(pk=sponsor.pk, active=True, version=1).exists()
    wall_sponsor = EventSponsor.objects.create(event=event, makerspace=space, label="Wall sponsor")
    link = SponsorEventLink.objects.create(event_sponsor=wall_sponsor, makerspace=space,
                                           sponsor=Sponsor.objects.create(makerspace=space, name="Ledger sponsor"))
    assert pair(command(client, "delete", route(event, wall_sponsor.pk), 1)) == (409, "sponsor_in_use")
    assert SponsorEventLink.objects.filter(pk=link.pk, event_sponsor=wall_sponsor).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="event.programme.sponsor_deleted").exists()
