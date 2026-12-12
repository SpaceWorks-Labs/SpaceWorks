"""COMP-1 (decision 976): the five new staff search sources, each behind its own action and capability."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.admin_api.search import search_hits
from apps.maintenance.models import WorkOrder
from apps.makerspaces.models import VolunteerHourEntry
from apps.organizations.models import Organization, OrganizationMakerspace
from apps.payments.donations.models import Donation, DonationCampaign
from apps.procurement.models import ToBuyItem
from tests.comp1.world import FEATURES, world
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _seed(space, machine, sm):
    org = Organization.objects.create(name="Zeta Robotics Club", slug="zeta-robotics")
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    WorkOrder.objects.create(makerspace=space, subject_type="machine", machine=machine, title="Zeta laser tube swap")
    ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Zeta soldering iron", created_by=sm)
    VolunteerHourEntry.objects.create(makerspace=space, member=sm, minutes=60, worked_on=timezone.now().date())
    campaign = DonationCampaign.objects.create(makerspace=space, name="Zeta fund", slug="zeta", currency="inr")
    Donation.objects.create(makerspace=space, campaign=campaign, amount="5.00", currency="inr", created_by=sm,
                            status="paid", paid_at=timezone.now())


def _entities(actor, space, term):
    return {hit["entity"] for hit in search_hits(actor, space, term, 5)}


def test_the_space_manager_finds_every_new_entity_and_the_route_documents_them():
    space, _kind, machine, sm, _member = world("comp1-search")
    _seed(space, machine, sm)
    assert {"organizations", "work_orders", "to_buy", "donations"} <= _entities(sm, space, "Zeta")
    assert "volunteers" in _entities(sm, space, sm.username[:6])
    reply = authenticated_client(sm).get(reverse("admin-search"), {"makerspace_id": space.pk, "q": "Zeta"})
    assert reply.status_code == 200
    by_entity = {row["entity"]: row for row in reply.json()["results"]}
    assert by_entity["work_orders"]["tab"] == "repairs" and by_entity["to_buy"]["tab"] == "tobuy"
    assert by_entity["organizations"]["label"] == "Zeta Robotics Club"


def test_a_plain_member_and_a_foreign_space_get_no_new_hits():
    space, _kind, machine, sm, member = world("comp1-search-refuse")
    _seed(space, machine, sm)
    assert not _entities(member, space, "Zeta") & {"organizations", "work_orders", "to_buy", "donations", "volunteers"}
    other, *_ = world("comp1-search-other")
    assert not _entities(sm, other, "Zeta")


def test_each_source_follows_its_own_capability_switch():
    space, _kind, machine, sm, _member = world("comp1-search-off", FEATURES - {"membership.volunteer_credit",
                                                                              "finance.donations", "machines.tobuy",
                                                                              "inventory.tobuy"})
    _seed(space, machine, sm)
    found = _entities(sm, space, "Zeta")
    assert "work_orders" in found and "organizations" in found
    assert not found & {"volunteers", "donations", "to_buy"}


def test_donations_need_a_finance_or_fundraising_action_not_just_staff():
    space, _kind, machine, sm, _member = world("comp1-search-fin")
    _seed(space, machine, sm)
    fundraiser = staff_account(space, "comp1-fundraiser", "fundraising")
    inventory = staff_account(space, "comp1-inv", "inventory_manager")
    assert "donations" in _entities(fundraiser, space, "Zeta")
    assert "donations" not in _entities(inventory, space, "Zeta")
    assert "organizations" not in _entities(inventory, space, "Zeta")
