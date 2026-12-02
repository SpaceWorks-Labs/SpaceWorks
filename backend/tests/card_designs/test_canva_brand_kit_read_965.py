"""Decision 965: the space brand kit may be READ by anyone who may edit a card design in that space, event organisers acting
through `EventOrganizer` included; WRITING stays with space staff (decision 964); an outsider still gets 404."""
import pytest

from apps.card_designs import resolution
from apps.events.models import EventOrganizer
from apps.organizations.models import Organization, OrganizationMembership
from tests.l3_local.helpers import card_event, card_space, client, manager, member

pytestmark = pytest.mark.django_db


def _organiser(space, event, slug):
    """A member with no staff role in the space who holds MANAGE_EVENTS through an organisation that organises the event."""
    user, _membership = member(space, f"org-{slug}")
    org = Organization.objects.create(name=f"Org {slug}", slug=f"org-{slug}")
    OrganizationMembership.objects.create(organization=org, user=user, status="active", granted_actions=["manage_events"])
    EventOrganizer.objects.create(event=event, organization=org)
    return user


def _url(space):
    return f"/api/v1/admin/makerspaces/{space.pk}/card-brand-kit"


def test_an_event_organiser_reads_the_kit_but_cannot_save_it():
    space = card_space("bk965-organiser", features=("events.id_cards",))
    event = card_event(space)
    resolution.get_or_create(space, "event_card", actor=manager(space), event=event)
    api = client(_organiser(space, event, "a"))
    assert api.get(_url(space)).status_code == 200
    assert api.put(_url(space), {"expected_revision": 0, "heading_font": "Outfit"}, format="json").status_code == 403


def test_an_outsider_and_a_plain_member_still_get_404_from_the_space_route():
    space = card_space("bk965-outsider", features=("events.id_cards",))
    event = card_event(space)
    resolution.get_or_create(space, "event_card", actor=manager(space), event=event)
    elsewhere = card_space("bk965-elsewhere")
    assert client(manager(elsewhere)).get(_url(space)).status_code == 404
    plain, _m = member(space, "plain")
    assert client(plain).get(_url(space)).status_code == 404


def test_the_design_route_already_lets_the_organiser_read_the_kit():
    space = card_space("bk965-design", features=("events.id_cards",))
    event = card_event(space)
    design, _ = resolution.get_or_create(space, "event_card", actor=manager(space), event=event)
    api = client(_organiser(space, event, "b"))
    assert api.get(f"/api/v1/admin/card-designs/{design.pk}/brand-kit").status_code == 200
