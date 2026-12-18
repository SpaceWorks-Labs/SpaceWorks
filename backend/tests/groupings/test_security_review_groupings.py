"""Independent security review of decision 960 (grouping-scoped staff).

Each test asserts the CORRECT behaviour. A test that fails today is a confirmed finding (see
handover/reports/codex/SECURITY-REVIEW-GROUPINGS.md); the test stays as the regression test for the fix.
"""
import pytest
from django.urls import reverse

from apps.groupings import assign
from tests.groupings.test_groupings_scope import World
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


@pytest.fixture
def world():
    w = World()
    w.scope_lead(w.north)  # the lead may only see north_novice
    return w


def _outside_names(world):
    return [world.members[k].user.username for k in ("kochi_novice", "south_expert", "none")]


def test_global_search_does_not_return_out_of_scope_members(world):
    client = authenticated_client(world.lead)
    response = client.get(reverse("admin-search"), {"makerspace_id": world.space.pk, "q": "gr-", "limit": 10})
    assert response.status_code == 200, response.content
    blob = str(response.data)
    for name in _outside_names(world):
        assert name not in blob, f"search leaked {name}"


def test_member_360_activity_is_404_for_an_out_of_scope_member(world):
    client = authenticated_client(world.lead)
    outside = world.members["kochi_novice"]
    url = reverse("admin-member-activity", kwargs={"makerspace_id": world.space.pk, "user_id": outside.user_id})
    assert client.get(url).status_code == 404


def test_membership_list_endpoint_is_scoped(world):
    client = authenticated_client(world.lead)
    response = client.get(reverse("admin-membership-list-create", kwargs={"makerspace_id": world.space.pk}))
    assert response.status_code == 200, response.content
    blob = str(response.data)
    for name in _outside_names(world):
        assert name not in blob, f"membership list leaked {name}"


def test_capabilities_write_is_refused_for_an_out_of_scope_member(world):
    client = authenticated_client(world.lead)
    outside = world.members["kochi_novice"]
    url = reverse("admin-membership-capabilities", kwargs={"pk": outside.pk})
    assert client.patch(url, {"can_refer": True}, format="json").status_code == 404


def test_identity_report_exports_are_scoped_to_the_viewers_members(world):
    from apps.operations.reports_completeness_people import build_roster_export
    # The runner only passes `actor` to builders listed in COMPLETENESS_ACTOR_REPORT_KEYS; roster-export is not.
    from apps.operations.report_definitions_completeness import COMPLETENESS_ACTOR_REPORT_KEYS
    assert "roster-export" in COMPLETENESS_ACTOR_REPORT_KEYS
    rows = build_roster_export(world.space.pk, actor=world.lead).records
    names = {r["name"] for r in rows}
    for name in _outside_names(world):
        assert name not in names


def test_non_digit_unicode_ids_do_not_crash_filters_or_join_values(world):
    """`"²".isdigit()` is True but `int("²")` raises: a 500 instead of an empty list / a 400."""
    from apps.groupings.filters import apply_grouping_filter, apply_smart_group_filter
    from apps.groupings.assign import clean_join_values
    from apps.makerspaces.models import MakerspaceMembership
    rows = MakerspaceMembership.objects.filter(makerspace=world.space)
    assert not apply_grouping_filter(rows, "²:²", world.space).exists()
    assert not apply_smart_group_filter(rows, "²", world.space).exists()
    world.region.ask_on_join = True
    world.region.save()
    from rest_framework.exceptions import ValidationError
    with pytest.raises(ValidationError):
        clean_join_values(world.space, {"²": 1})


def test_smart_group_write_is_space_wide_and_refused_to_a_scoped_actor(world):
    """A smart group is shared space configuration (published for renewal eligibility / reminder targeting)."""
    client = authenticated_client(world.lead)
    url = reverse("admin-smart-groups", kwargs={"makerspace_id": world.space.pk})
    response = client.post(url, {"name": "scoped-lead-made", "definition": {"all": []}}, format="json")
    assert response.status_code in (400, 403), response.status_code


def test_scoped_actor_own_past_actions_do_not_expose_members_that_left_their_scope(world):
    """Activity feed: `Q(actor_id=viewer)` is OR-ed in, so a member moved out of scope stays visible in the feed."""
    from apps.audit.models import AuditLog
    inside = world.members["north_novice"]
    assign.set_member_value(world.lead, inside, world.level.pk, world.expert.pk, action="manage_members")
    assign.set_member_value(world.admin, inside, world.region.pk, world.south.pk)  # moved out of the lead's scope
    client = authenticated_client(world.lead)
    response = client.get(reverse("admin-activity", kwargs={"makerspace_id": world.space.pk}))
    assert response.status_code == 200, response.content
    ids = {row["member_id"] for row in response.data["results"]}
    assert inside.pk not in ids
    assert AuditLog.objects.filter(actor=world.lead).exists()
