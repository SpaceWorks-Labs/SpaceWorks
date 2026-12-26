"""unit-scope-1 (decisions 2196, 2237): event routes that name a person stay inside a limited organiser's unit.

The door is the exception: any valid person is admitted, and the answer is only the result.
"""
import pytest
from django.urls import reverse

from apps.events.broadcasts import registrations as audience
from apps.events.checkin_roster import minimum_roster
from apps.events.models import EventBroadcast, EventRegistration
from apps.events.models_venue_fees import EventVenueFee
from apps.events.views_admin_event_detail import _manageable_registration
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
from tests.accounts.account_factories import grant_staff_role
from tests.events.admitted_setup_r41_cx11a import admitted
from tests.events.checkin_helpers import client_for
from tests.events.collab_helpers import make_member
from tests.events.orders_helpers import l6_space, verified
from tests.events.test_registration_queue_a22 import _event

pytestmark = pytest.mark.django_db


class World:
    def __init__(self, slug):
        self.space = l6_space(slug)
        self.space.enabled_modules = sorted(set(self.space.enabled_modules) | {"member_accounts", "membership"})
        self.space.enabled_features = sorted(set(self.space.enabled_features) | {
            "membership.units", "membership.unit_scoped_staff", "events.offline_checkin"})
        self.space.save(update_fields=["enabled_modules", "enabled_features"])
        self.boss, self.lead = verified(f"{slug}-boss"), verified(f"{slug}-lead")
        grant_staff_role(self.boss, self.space, role_slug="space_manager")
        staff = grant_staff_role(self.lead, self.space, role_slug="space_manager")
        unit = MemberUnit.objects.create(makerspace=self.space, name="North", slug="north", code="N", path="/N/")
        StaffUnitScope.objects.create(makerspace=self.space, membership=staff, unit=unit)
        self.near, self.far = make_member(self.space, f"{slug}-near"), make_member(self.space, f"{slug}-far")
        MembershipUnit.objects.create(makerspace=self.space, unit=unit,
                                      membership=MakerspaceMembership.objects.get(makerspace=self.space, user=self.near))
        self.event = _event(self.space, "Scoped", capacity=10)
        self.rows = {name: EventRegistration.objects.create(
            event=self.event, member=user, name=name, email=user.email, status="registered",
            registration_audience="accounts") for name, user in (("near", self.near), ("far", self.far))}


@pytest.fixture
def world():
    return World("unit-scope-1")


def test_offline_roster_names_only_the_unit_but_admits_everyone(world):
    def roster(actor):
        # The download runs inside its event's admission; the station has no actor and is let in by staff here.
        with admitted(world.event, actor or world.boss, command="services_capabilities.authority_read"):
            return minimum_roster(world.event, actor)

    limited = {row["registration_id"]: row["name"] for row in roster(world.lead)}
    assert limited == {world.rows["near"].pk: "near", world.rows["far"].pk: ""}
    for actor in (world.boss, None):  # None is the event station, the door itself
        assert {row["name"] for row in roster(actor)} == {"near", "far"}


def test_marking_attendance_admits_another_unit_and_returns_only_the_result(world):
    url = reverse("admin-event-registration-mark-attended", kwargs={"pk": world.rows["far"].pk})
    response = client_for(world.lead).post(url, {}, format="json")
    assert response.status_code == 200, response.data
    assert set(response.data) == {"id", "event_id", "name", "status"}
    with pytest.raises(Exception):
        _manageable_registration(world.lead, world.rows["far"].pk)


def test_venue_fee_of_a_payer_outside_the_unit_is_absent(world):
    EventVenueFee.objects.create(event=world.event, makerspace=world.space, payer=world.far, mode="custom", amount=500)
    url = reverse("admin-event-venue-fee", kwargs={"pk": world.event.pk})
    assert client_for(world.lead).get(url).status_code == 404
    assert client_for(world.boss).get(url).status_code == 200


def test_a_limited_senders_broadcast_reaches_their_unit_only(world):
    for actor, expected in ((world.lead, {"near"}), (world.boss, {"near", "far"})):
        campaign = EventBroadcast(event=world.event, makerspace=world.space, created_by=actor,
                                  statuses=["registered"])
        assert {row.name for row in audience(campaign)} == expected
