"""Decision 2301 (unit-scope-wider-4 F2, wider-1 F8): room, event and series access never gets round a unit limit.

A grant row has no unit limit of its own, so whoever holds one works for every unit. The database-free cases check
the one shared rule; the PostgreSQL cases run it through the routes of rooms, events and series.
"""
from datetime import time, timedelta
from types import SimpleNamespace as NS

import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.rbac import Action
from apps.bookings.models import BookingSpaceStaffGrant, BookingSpaceStaffGrantInvite
from apps.bookings.services_staff_grants import ADAPTER as ROOMS
from apps.events import speaker_identity
from apps.events.models import EventSeries, EventSpeaker, EventStaffGrant, EventStaffGrantInvite
from apps.events.services_staff_grants import ADAPTER as EVENTS
from apps.makerspaces import resource_grants_services as lifecycle
from apps.makerspaces.models_member_units import StaffUnitScope
from tests.admin_api.test_member_scope_b15 import World
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, forbids, limits, refused  # noqa: F401
from tests.bookings.staff_grant_helpers import client_for
from tests.events.ticketing_helpers import account, open_event
from tests.machines.certification_helpers import _bookable

TARGET = NS(makerspace_id=SPACE.pk)
ADAPTERS = pytest.mark.parametrize("adapter,action", [(ROOMS, Action.MANAGE_BOOKINGS), (EVENTS, Action.MANAGE_EVENTS)])


def _rule(adapter, permissions, operation, row=None):
    from dataclasses import replace
    adapter = replace(adapter, held=lambda grant: grant.permissions)
    return lifecycle._require_unit(adapter, ACTOR, TARGET, permissions, operation, row)


@ADAPTERS
def test_a_unit_limited_manager_invites_nobody(limits, adapter, action):  # noqa: F811
    assert adapter.limit_action == action
    _rule(adapter, ["check_in"], "create_invite")
    limits.narrow = {action}
    assert refused(_rule, adapter, ["check_in"], "create_invite")


@ADAPTERS
def test_an_invitation_stops_working_once_its_sender_is_limited(limits, adapter, action):  # noqa: F811
    row = NS(permissions=["check_in"])
    _rule(adapter, ["check_in"], "redeem_invite", row)
    limits.narrow = {action}
    with pytest.raises(PermissionDenied) as caught:
        _rule(adapter, ["check_in"], "redeem_invite", row)
    assert caught.value.detail["code"] == "unit_scope_forbids"
    assert "Ask for a new invitation" in caught.value.detail["detail"]


@ADAPTERS
def test_a_unit_limited_manager_may_take_permissions_away_but_not_add_any(limits, monkeypatch, adapter, action):  # noqa: F811
    seen = []
    monkeypatch.setattr(lifecycle, "require_user_in_scope", lambda actor, space, user, act: seen.append((user, act)))
    row = NS(permissions=["check_in", "edit_details"], user_id=9, makerspace_id=SPACE.pk)
    limits.narrow = {action}
    _rule(adapter, ["check_in"], "update_permissions", row)
    _rule(adapter, (), "revoke_grant", row)
    assert seen == [(9, action)] * 2
    assert refused(_rule, adapter, ["check_in", "manage_registrations"], "update_permissions", row)


@ADAPTERS
def test_a_person_of_another_unit_answers_like_a_missing_row(limits, monkeypatch, adapter, action):  # noqa: F811
    def outside(*_args):
        raise Http404()
    monkeypatch.setattr(lifecycle, "require_user_in_scope", outside)
    row = NS(permissions=["check_in"], user_id=9, makerspace_id=SPACE.pk)
    for permissions, operation in ((["check_in"], "update_permissions"), ((), "revoke_grant")):
        with pytest.raises(Http404):
            _rule(adapter, permissions, operation, row)


def test_the_shared_check_runs_the_unit_rule_for_both_kinds_of_authority(limits):  # noqa: F811
    from dataclasses import replace
    limits.narrow = {Action.MANAGE_BOOKINGS}
    plain = replace(ROOMS, can_manage=lambda *a: True, can=lambda *a: True)
    validated = replace(plain, active=lambda *a: True, subset_validator=lambda **k: True)
    for adapter in (plain, validated):
        assert refused(lifecycle._require_subset, adapter, ACTOR, TARGET, ["check_in"], authority_locked=True)


def test_a_unit_limited_organiser_gives_no_door_access_with_a_speaker(limits, monkeypatch):  # noqa: F811
    for name in ("require", "can_manage_grants", "can"):
        monkeypatch.setattr(speaker_identity.event_authority, name, lambda *a, **k: True)
    speaker_identity._require_link_authority(ACTOR, TARGET, True)
    limits.narrow = {Action.MANAGE_EVENTS}
    speaker_identity._require_link_authority(ACTOR, TARGET, False)
    assert refused(speaker_identity._require_link_authority, ACTOR, TARGET, True)


# --- PostgreSQL: the routes ---------------------------------------------------------------------------------------

def _world(slug):
    world = World(slug)
    space = world.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"bookings", "events"})
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.staff_grants"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return world


def _room(world):
    return "booking", _bookable(world.space), BookingSpaceStaffGrant, BookingSpaceStaffGrantInvite


def _event(world):
    return "event", open_event(world.space), EventStaffGrant, EventStaffGrantInvite


def _series(world):
    series = EventSeries.objects.create(
        makerspace=world.space, title="Weekly", recurrence_timezone="UTC", duration_minutes=60,
        dtstart_local_date=(timezone.now() + timedelta(days=1)).date(), dtstart_local_time=time(18, 30),
        recurrence_rule="FREQ=WEEKLY;COUNT=3", status=EventSeries.Status.PUBLISHED)
    return "series", series, EventStaffGrant, EventStaffGrantInvite


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("make", [_room, _event, _series])
def test_access_rows_follow_the_managers_unit(make):
    world = _world(f"w4f2-{make.__name__.strip('_')}")
    kind, target, grants, invites = make(world)
    rows = "event" if kind == "series" else kind
    lead, boss = client_for(world.lead), client_for(world.boss)
    invite_url = reverse(f"admin-{kind}-staff-invites", args=[target.pk])
    redeem = reverse(f"{rows}-staff-invite-redeem")

    def invited(member):
        sent = boss.post(invite_url, {"permissions": ["edit_details"]}, format="json")
        assert sent.status_code == 201, sent.json()
        assert client_for(member.user).post(redeem, {"token": sent.json()["token"]}, format="json").status_code == 200
        return grants.objects.get(user_id=member.user_id)

    near, far = invited(world.near), invited(world.far)
    listing = reverse(f"admin-{kind}-staff-grants", args=[target.pk])
    assert [row["id"] for row in lead.get(listing).json()["results"]] == [near.pk]
    assert {row["id"] for row in boss.get(listing).json()["results"]} == {near.pk, far.pk}
    assert lead.get(invite_url).json()["count"] == 0 and boss.get(invite_url).json()["count"] == 2

    def detail(row):
        return reverse(f"admin-{rows}-staff-grant-detail", args=[row.pk])

    def revoke(row):
        return reverse(f"admin-{rows}-staff-grant-revoke", args=[row.pk])

    assert lead.patch(detail(far), {"permissions": ["edit_details"]}, format="json").status_code == 404
    assert lead.patch(detail(far), {}, format="json").status_code == 404  # no hint before the body is read
    assert lead.post(revoke(far)).status_code == 404
    assert forbids(lead.patch(detail(near), {"permissions": ["edit_details", "check_in"]}, format="json"))
    assert forbids(lead.post(invite_url, {"permissions": ["check_in"]}, format="json"))
    assert invites.objects.count() == 2
    for row in (near, far):
        row.refresh_from_db()
        assert row.permissions == ["edit_details"] and row.revoked_at is None

    assert lead.patch(detail(near), {"permissions": ["edit_details"]}, format="json").status_code == 200
    assert boss.patch(detail(far), {"permissions": ["check_in"]}, format="json").status_code == 200
    assert lead.post(revoke(near)).status_code == 200


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("make", [_room, _event, _series])
def test_an_invitation_made_before_the_limit_opens_nothing(make):
    world = _world(f"w4f2b-{make.__name__.strip('_')}")
    kind, target, grants, invites = make(world)
    rows = "event" if kind == "series" else kind
    limit = StaffUnitScope.objects.get(makerspace=world.space)
    StaffUnitScope.objects.filter(pk=limit.pk).delete()
    lead, boss = client_for(world.lead), client_for(world.boss)
    invite_url = reverse(f"admin-{kind}-staff-invites", args=[target.pk])
    token = lead.post(invite_url, {"permissions": ["check_in"]}, format="json").json()["token"]
    of_boss = boss.post(invite_url, {"permissions": ["check_in"]}, format="json").json()["id"]
    limit.save(force_insert=True)

    stranger = client_for(account("w4f2-second-account"))
    assert forbids(stranger.post(reverse(f"{rows}-staff-invite-redeem"), {"token": token}, format="json"))
    assert not grants.objects.exists()
    mine = lead.get(invite_url).json()["results"]
    assert [row["id"] for row in mine] == [invites.objects.get(created_by=world.lead).pk]
    assert lead.post(reverse(f"admin-{rows}-staff-invite-revoke", args=[of_boss])).status_code == 404
    assert lead.post(reverse(f"admin-{rows}-staff-invite-revoke", args=[mine[0]["id"]])).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_a_speaker_claim_gives_no_door_access_once_its_sender_is_limited():
    world = _world("w4f2-speaker")
    event = open_event(world.space)
    lead = client_for(world.lead)
    invite = reverse("admin-event-speaker-invite", args=[event.pk])
    assert forbids(lead.post(invite, {"display_name": "Ada", "grant_check_in": True}, format="json"))
    assert not EventSpeaker.objects.exists()
    assert lead.post(invite, {"display_name": "Ada", "grant_check_in": False}, format="json").status_code == 201

    _speaker, url = speaker_identity.invite_speaker(event, actor=world.boss, name="Bo", grant_check_in=True)
    EventSpeaker.objects.filter(pk=_speaker.pk).update(assigned_by=world.lead)
    claimant = account("w4f2-claimant")
    speaker_identity.claim_speaker(url.split("#token=")[1], actor=claimant)
    assert not EventStaffGrant.objects.filter(user=claimant).exists()
