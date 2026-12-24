"""Decision 960 (groupings): staff scope by grouping value. Security-critical: leak attempts and unscoped staff."""
import pytest
from django.http import Http404
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.groupings import assign, services
from apps.groupings.models import GroupingValue, StaffGroupingScope
from apps.groupings.smart import smart_group_queryset
from apps.groupings.models import SmartGroup
from apps.makerspaces import member_unit_scope as scope
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]
MEMBERS = "manage_members"


class World:
    def __init__(self):
        self.space = live_space("groupings-space", MODULE_KEYS)
        self.other = live_space("groupings-other", MODULE_KEYS)
        self.admin = make_staff(self.space, username="gr-admin")
        self.region = services.create_dimension(self.admin, self.space, name="Region", kind="tree")
        self.level = services.create_dimension(self.admin, self.space, name="Level")
        self.south = services.create_value(self.admin, self.region, name="South")
        self.kochi = services.create_value(self.admin, self.region, name="Kochi", parent_id=self.south.pk)
        self.north = services.create_value(self.admin, self.region, name="North")
        self.novice = services.create_value(self.admin, self.level, name="Novice")
        self.expert = services.create_value(self.admin, self.level, name="Expert")
        self.members = {}
        for key, (region, level) in {"kochi_novice": (self.kochi, self.novice), "south_expert": (self.south, self.expert),
                                     "north_novice": (self.north, self.novice), "none": (None, None)}.items():
            user = make_member(self.space, username=f"gr-{key}")
            row = MakerspaceMembership.objects.get(makerspace=self.space, user=user)
            if region:
                assign.set_member_value(self.admin, row, self.region.pk, region.pk)
                assign.set_member_value(self.admin, row, self.level.pk, level.pk)
            self.members[key] = row
        self.lead = make_staff(self.space, username="gr-lead")
        self.lead_row = MakerspaceMembership.staff_tracks.get(makerspace=self.space, user=self.lead)

    def scope_lead(self, *values):
        assign.set_staff_scope(self.admin, self.lead_row, [v.pk for v in values])

    def visible(self, actor=None):
        rows = MakerspaceMembership.objects.filter(makerspace=self.space)
        return {k: m for k, m in self.members.items()
                if scope.narrow_memberships(rows, actor or self.lead, self.space.pk, MEMBERS).filter(pk=m.pk).exists()}


@pytest.fixture
def world():
    return World()


def test_unscoped_staff_see_everyone(world):
    assert set(world.visible()) == set(world.members)
    assert scope.allowed_member_ids(world.lead, world.space.pk, MEMBERS) is None


def test_scoped_to_a_tree_value_covers_its_subtree_only(world):
    world.scope_lead(world.south)
    assert set(world.visible()) == {"kochi_novice", "south_expert"}
    assert set(world.visible(world.admin)) == set(world.members)  # unscoped admin unchanged


def test_values_in_one_dimension_are_ored_and_dimensions_anded(world):
    world.scope_lead(world.kochi, world.north)
    assert set(world.visible()) == {"kochi_novice", "north_novice"}
    world.scope_lead(world.kochi, world.north, world.novice)
    assert set(world.visible()) == {"kochi_novice", "north_novice"}
    world.scope_lead(world.south, world.novice)
    assert set(world.visible()) == {"kochi_novice"}


def test_member_with_no_value_is_hidden_from_a_scoped_actor(world):
    world.scope_lead(world.south, world.north)
    assert "none" not in world.visible()


def test_leaks_are_closed_detail_service_and_ids(world):
    world.scope_lead(world.north)
    outside = world.members["kochi_novice"]
    assert not scope.member_in_scope(world.lead, outside, MEMBERS)
    with pytest.raises(Http404):
        scope.require_member_in_scope(world.lead, outside, MEMBERS)
    assert scope.allowed_member_ids(world.lead, world.space.pk, MEMBERS) == {world.members["north_novice"].pk}
    with pytest.raises(Http404):
        assign.set_member_value(world.lead, outside, world.level.pk, world.expert.pk, action=MEMBERS)


def test_scoped_actor_cannot_hand_out_values_outside_scope_or_clear_a_scoped_dimension(world):
    world.scope_lead(world.north)
    inside = world.members["north_novice"]
    with pytest.raises(Exception) as err:
        assign.set_member_value(world.lead, inside, world.region.pk, world.south.pk, action=MEMBERS)
    assert err.value.detail["code"] == "grouping_scope_forbids"
    with pytest.raises(Exception) as err:
        assign.set_member_value(world.lead, inside, world.region.pk, None, action=MEMBERS)
    assert err.value.detail["code"] == "grouping_scope_forbids"
    assign.set_member_value(world.lead, inside, world.level.pk, world.expert.pk, action=MEMBERS)  # unscoped dimension


def test_scoped_actor_cannot_change_space_wide_settings_or_scopes(world):
    world.scope_lead(world.north)
    with pytest.raises(PermissionDenied):
        scope.require_space_wide(world.lead, world.space.pk, rbac.Action.MANAGE_MAKERSPACE)
    with pytest.raises(PermissionDenied):
        assign.set_staff_scope(world.lead, world.lead_row, [])


def test_unknown_lookup_fails_closed_for_a_scoped_actor_only(world):
    world.scope_lead(world.north)
    rows = MakerspaceMembership.objects.filter(makerspace=world.space)
    assert not scope.narrow_by_unit_lookup(rows, world.lead, world.space.pk, "unit__path", MEMBERS).exists()
    assert scope.narrow_by_unit_lookup(rows, world.admin, world.space.pk, "unit__path", MEMBERS).count() == rows.count()


def test_join_requests_follow_the_values_the_applicant_chose(world):
    from apps.groupings.models import RequestGroupingValue
    from apps.makerspaces.models import MembershipRequest
    user = make_member(world.space, username="gr-applicant")
    mine = MembershipRequest.objects.create(makerspace=world.space, user=user, kind="request", state="requested",
                                            requested_by=user)
    other = MembershipRequest.objects.create(makerspace=world.space, user=world.admin, kind="request",
                                             state="requested", requested_by=world.admin)
    RequestGroupingValue.objects.create(makerspace=world.space, request=mine, dimension=world.region, value=world.north)
    RequestGroupingValue.objects.create(makerspace=world.space, request=other, dimension=world.region, value=world.south)
    world.scope_lead(world.north)
    rows = MembershipRequest.objects.filter(makerspace=world.space)
    seen = scope.narrow_by_unit_lookup(rows, world.lead, world.space.pk, "unit_choice__unit__path", MEMBERS)
    assert set(seen.values_list("pk", flat=True)) == {mine.pk}
    with pytest.raises(Http404):
        scope.require_request_in_scope(world.lead, other, MEMBERS)


def test_organization_grant_or_switch_off_lifts_the_narrowing(world):
    world.scope_lead(world.north)
    assert set(world.visible()) == {"north_novice"}
    world.space.enabled_features = [f for f in world.space.enabled_features if f != "membership.grouping_scoped_staff"]
    world.space.save()
    assert set(world.visible()) == set(world.members)


def test_smart_group_stays_inside_the_viewers_scope(world):
    world.scope_lead(world.north)
    everyone = SmartGroup.objects.create(makerspace=world.space, name="all", definition={"all": []})
    ids = set(smart_group_queryset(everyone, world.space, actor=world.lead).values_list("pk", flat=True))
    assert ids == {world.members["north_novice"].pk}


def test_api_register_filters_and_detail_do_not_leak(world):
    world.scope_lead(world.north)
    client = authenticated_client(world.lead)
    url = reverse("admin-member-register", kwargs={"makerspace_id": world.space.pk})
    for query in ("", f"?grouping={world.region.pk}:{world.south.pk}", "?smart_group=999999"):
        response = client.get(url + query)
        assert response.status_code == 200, response.content
        rows = response.data["results"] if isinstance(response.data, dict) and "results" in response.data else response.data
        blob = str(rows)
        assert world.members["kochi_novice"].user.username not in blob
        assert world.members["south_expert"].user.username not in blob
    detail = reverse("admin-membership-groupings", kwargs={
        "makerspace_id": world.space.pk, "membership_id": world.members["kochi_novice"].pk})
    assert client.get(detail).status_code == 404
    assert client.put(detail, {"values": {str(world.level.pk): world.expert.pk}}, format="json").status_code == 404
    inside = reverse("admin-membership-groupings", kwargs={
        "makerspace_id": world.space.pk, "membership_id": world.members["north_novice"].pk})
    assert client.get(inside).status_code == 200


def test_cross_tenant_ids_are_refused(world):
    foreign_dim = services.create_dimension(make_staff(world.other, username="gr-other"), world.other, name="Region")
    foreign = services.create_value(make_staff(world.other, username="gr-other2"), foreign_dim, name="X")
    with pytest.raises(Exception):
        assign.set_member_value(world.admin, world.members["none"], foreign_dim.pk, foreign.pk)
    with pytest.raises(Exception):
        assign.set_staff_scope(world.admin, world.lead_row, [foreign.pk])
    assert not StaffGroupingScope.objects.filter(value=foreign).exists()
    assert GroupingValue.objects.filter(makerspace=world.other).count() == 1


def test_scoped_staff_unscoped_roles_are_unaffected_by_other_peoples_scopes(world):
    world.scope_lead(world.north)
    second = make_staff(world.space, username="gr-second")
    assert set(world.visible(second)) == set(world.members)
