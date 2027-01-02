"""Line-web-02-r3 F8 (waiver version, server half) and F9 (member guest-pass lists are paged)."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.guest_pass_lifecycle import WaiverChanged
from apps.makerspaces.models import GuestPass, MakerspaceWaiver
from apps.makerspaces.serializers_guest_passes import (
    HolderPassListSerializer, SponsorGuestPageSerializer, WaiverAcceptSerializer,
)
from tests.makerspaces.l4_helpers import space_with_manager
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client


# DB-free ---------------------------------------------------------------------------------------

def test_waiver_changed_is_a_409_carrying_the_current_waiver():
    error = WaiverChanged(SimpleNamespace(body="New rules.", version="v3"))
    assert error.status_code == 409 and error.error_code == "waiver_changed"
    assert error.detail["code"] == "waiver_changed"
    assert error.detail["waiver"] == {"has_waiver": True, "body": "New rules.", "version": "v3"}


def test_the_accept_body_takes_an_optional_version_and_the_lists_document_their_page():
    assert WaiverAcceptSerializer(data={"accepted": True}).is_valid()
    assert WaiverAcceptSerializer(data={"accepted": True, "version": "v2"}).is_valid()
    assert not WaiverAcceptSerializer(data={"accepted": True, "version": "v" * 65}).is_valid()
    assert {"count", "next", "previous", "results", "passes", "visits_30d"} <= set(HolderPassListSerializer().fields)
    assert {"count", "next", "previous", "results"} == set(SponsorGuestPageSerializer().fields)


# PostgreSQL ------------------------------------------------------------------------------------

def _pass(space, holder, *, days_ago=0, sponsor=None):
    starts = timezone.now() - timedelta(days=days_ago)
    return GuestPass.objects.create(makerspace=space, holder=holder, sponsor=sponsor, kind=GuestPass.Kind.DAY,
                                    valid_from=starts, valid_until=starts + timedelta(hours=8),
                                    pass_date=starts.date())


@pytest.mark.django_db
def test_accepting_a_waiver_that_changed_while_it_was_read_stamps_nothing():
    space, _ = space_with_manager("lw02r3-waiver")
    _on(space)
    guest = user("lw02r3-waiver-guest")
    row = _pass(space, guest)
    MakerspaceWaiver.objects.create(makerspace=space, body="Old rules.", version="v2", is_active=True)
    MakerspaceWaiver.objects.filter(makerspace=space).update(is_active=False)
    MakerspaceWaiver.objects.create(makerspace=space, body="New rules.", version="v3", is_active=True)
    client = authenticated_client(guest)
    url = reverse("member-guest-pass-waiver", args=[space.pk, row.pk])

    stale = client.post(url, {"accepted": True, "version": "v2"}, format="json")
    assert stale.status_code == 409
    assert stale.json()["code"] == "waiver_changed"
    assert stale.json()["waiver"] == {"has_waiver": True, "body": "New rules.", "version": "v3"}
    row.refresh_from_db()
    assert row.waiver_version in ("", None) and row.waiver_accepted_at is None

    accepted = client.post(url, {"accepted": True, "version": "v3"}, format="json")
    assert accepted.status_code == 200
    row.refresh_from_db()
    assert row.waiver_version == "v3"
    # An older client that sends no version keeps today's behaviour.
    assert client.post(url, {"accepted": True}, format="json").status_code == 200


@pytest.mark.django_db
def test_my_guest_passes_are_paged_with_the_legacy_keys_kept():
    space, _ = space_with_manager("lw02r3-mine")
    _on(space)
    guest = user("lw02r3-mine-guest")
    for day in range(30):
        _pass(space, guest, days_ago=day)
    client = authenticated_client(guest)
    url = reverse("member-guest-passes", args=[space.pk])
    first = client.get(url).json()
    assert first["count"] == 30 and first["next"] and first["previous"] is None
    assert len(first["results"]) == 24 and first["passes"] == first["results"]
    assert {"visits_30d", "join_threshold", "should_prompt_join"} <= set(first)
    second = client.get(url + "?page=2").json()
    assert len(second["results"]) == 6 and second["next"] is None


@pytest.mark.django_db
def test_sponsored_guests_page_with_page_and_stay_a_list_without_it():
    space, _ = space_with_manager("lw02r3-sponsored")
    _on(space)
    sponsor = _member(space, "lw02r3-sponsor")
    for index in range(30):
        _pass(space, user(f"lw02r3-guest-{index}"), days_ago=index, sponsor=sponsor)
    GuestPass.objects.filter(makerspace=space).update(status="active")  # decision 2278: only guests who took part
    client = authenticated_client(sponsor)
    url = reverse("member-sponsored-guests", args=[space.pk])
    paged = client.get(url + "?page=1").json()
    assert paged["count"] == 30 and paged["next"] and len(paged["results"]) == 24
    assert isinstance(client.get(url).json(), list)
