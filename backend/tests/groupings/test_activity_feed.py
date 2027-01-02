"""Decision 960 (item 8): the per-space activity feed is scoped, filtered and paginated."""
import pytest
from django.urls import reverse

from apps.groupings import assign, services
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def feed(client, space, query=""):
    return client.get(reverse("admin-activity", kwargs={"makerspace_id": space.pk}) + query)


def test_feed_is_per_space_filtered_and_labelled():
    space, other = live_space("act-space", MODULE_KEYS), live_space("act-other", MODULE_KEYS)
    admin = make_staff(space, username="act-admin")
    foreign = make_staff(other, username="act-foreign")
    dim = services.create_dimension(admin, space, name="Region")
    services.create_dimension(foreign, other, name="Elsewhere")
    client = authenticated_client(admin)
    response = feed(client, space)
    assert response.status_code == 200
    assert {row["makerspace"] for row in response.data["results"]} == {space.pk}
    row = next(r for r in response.data["results"] if r["action"] == "grouping.dimension_created")
    assert row["action_label"] == "Grouping dimension created" and row["meta"]["dimension_id"] == dim.pk
    assert feed(client, space, f"?actor={admin.pk}").data["count"] >= 1
    assert feed(client, space, "?area=zzz").status_code == 400
    # 733: another space's feed answers this reader exactly like a space that does not exist.
    foreign, missing = feed(client, other), client.get(reverse("admin-activity", kwargs={"makerspace_id": 2147483647}))
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content)
    assert foreign.status_code == 404 and foreign.data["code"] == "not_found"


def test_scoped_viewer_only_sees_entries_about_members_in_scope():
    space = live_space("act-scope", MODULE_KEYS)
    admin = make_staff(space, username="act-sadmin")
    dim = services.create_dimension(admin, space, name="Region")
    north, south = (services.create_value(admin, dim, name=n) for n in ("North", "South"))
    rows = {}
    for key, value in (("n", north), ("s", south)):
        user = make_member(space, username=f"act-{key}")
        rows[key] = MakerspaceMembership.objects.get(makerspace=space, user=user)
        assign.set_member_value(admin, rows[key], dim.pk, value.pk)
    lead = make_staff(space, username="act-lead")
    assign.set_staff_scope(admin, MakerspaceMembership.staff_tracks.get(makerspace=space, user=lead), [north.pk])
    data = feed(authenticated_client(lead), space).data["results"]
    assert {r["member_id"] for r in data if r["member_id"]} <= {rows["n"].pk}
    assert not any(r["action"].startswith("grouping.dimension") for r in data)
    # The audit list answers the same reader with the same rows: nothing about the other group's member.
    listed = authenticated_client(lead).get(f"/api/v1/admin/audit-logs?makerspace={space.pk}").data["results"]
    assert {r["id"] for r in listed} == {r["id"] for r in data}
    everyone = authenticated_client(admin).get(f"/api/v1/admin/audit-logs?makerspace={space.pk}").data["results"]
    assert str(rows["s"].pk) in str(everyone) and len(everyone) > len(listed)
    unscoped = feed(authenticated_client(admin), space, f"?member={rows['s'].pk}").data["results"]
    assert unscoped and all(r["member_id"] == rows["s"].pk for r in unscoped)


def test_feed_paginates_at_24():
    space = live_space("act-page", MODULE_KEYS)
    admin = make_staff(space, username="act-padmin")
    dim = services.create_dimension(admin, space, name="Many")
    for i in range(30):
        services.create_value(admin, dim, name=f"v{i}")
    page = feed(authenticated_client(admin), space).data
    assert len(page["results"]) == 24 and page["next"]
