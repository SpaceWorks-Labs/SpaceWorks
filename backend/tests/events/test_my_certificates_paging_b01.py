"""backend-B01 F5: a member can reach every certificate they hold, a page at a time."""
import pytest
from django.urls import reverse

from apps.events.certificates import holder, output_views
from tests.events.collab_helpers import client_for, make_member, make_space

pytestmark = pytest.mark.django_db


class Owned(list):
    """A stand-in for the owned queryset: the view only counts and slices it."""

    def count(self):
        return len(self)


def test_page_reaches_past_two_hundred_and_the_plain_list_is_unchanged(monkeypatch):
    space = make_space("b01-certs")
    member = make_member(space, "b01-holder")
    monkeypatch.setattr(output_views, "require_member_space", lambda user, pk: space)
    monkeypatch.setattr(holder, "owned", lambda actor, s: Owned(range(201)))
    monkeypatch.setattr(holder, "project", lambda row: {
        "id": row, "event_id": 1, "event_title": "Build", "event_date": "2026-10-01T00:00:00Z", "issuer_name": "Lab",
        "kind": "attendance", "kind_title": "Attendance", "award": "", "status": "active",
        "issued_at": "2026-10-01T00:00:00Z", "revision": 1, "serial": "11111111-1111-1111-1111-111111111111",
        "verifiable": False, "verify_url": None, "holder_name_public": False})
    client = client_for(member)
    url = reverse("events-programme-member-certificates", kwargs={"makerspace_id": space.pk})
    assert len(client.get(url).json()) == 200
    last = client.get(url, {"page": 5}).json()
    assert (last["count"], [row["id"] for row in last["results"]], last["next"]) == (201, [200], None)

