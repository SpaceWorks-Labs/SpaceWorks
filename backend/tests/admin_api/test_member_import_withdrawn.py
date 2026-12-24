"""backend-B15-r3 F2: importing someone again after their invitation was withdrawn invites them again."""
import pytest

from apps.admin_api.bulk_import_members import existing_state, plan_rows
from apps.admin_api.bulk_import_members_apply import apply_members
from apps.makerspaces.membership_revocation import revoke_request
from apps.makerspaces.models import ImportedMember, MembershipRequest
from tests.admin_api.test_member_scope_b15 import World

pytestmark = pytest.mark.django_db(transaction=True)

MAPPING = {"email": "Email", "member_number": "Id"}
ROWS = [{"Email": "asha@example.test", "Id": "A-1"}]


def test_a_withdrawn_import_invitation_is_replaced_by_a_new_one():
    world = World("r3-withdrawn")
    apply_members(world.boss, world.space, ROWS, MAPPING)
    first = ImportedMember.objects.get()
    revoke_request(world.boss, first.invitation)
    first.refresh_from_db()
    assert first.status == ImportedMember.Status.CANCELLED
    _, results = apply_members(world.boss, world.space, ROWS, MAPPING)
    assert [(row["action"], row["status"], row["reason"]) for row in results] == [("create", "invited", "")]
    assert MembershipRequest.objects.filter(state="invited").count() == 1


def test_a_row_left_invited_by_an_older_withdrawal_is_planned_as_new():
    world = World("r3-stale")
    apply_members(world.boss, world.space, ROWS, MAPPING)
    MembershipRequest.objects.update(state="revoked")
    planned = plan_rows(world.space, ROWS, MAPPING, existing=existing_state(world.space, world.boss))
    assert [row["action"] for row in planned] == ["create"]
    apply_members(world.boss, world.space, ROWS, MAPPING)
    assert sorted(ImportedMember.objects.values_list("status", flat=True)) == ["cancelled", "invited"]


def test_the_review_list_has_a_second_page_and_an_approval_says_whether_it_invited():
    from django.urls import reverse

    from tests.return_helpers import authenticated_client

    world = World("r3-pages")
    rows = [{"Email": f"p{n}@example.test"} for n in range(25)]
    apply_members(world.boss, world.space, rows, {"email": "Email"}, unit_id=world.inside.pk, verify=True)
    client = authenticated_client(world.boss)
    url = reverse("admin-member-import-reviews", kwargs={"makerspace_id": world.space.pk})
    first, second = client.get(url).data, client.get(f"{url}?page=2").data
    assert (first["count"], len(first["results"]), len(second["results"])) == (25, 24, 1)
    assert len({row["id"] for row in [*first["results"], *second["results"]]}) == 25
    approve = reverse("admin-member-import-review-approve",
                      kwargs={"makerspace_id": world.space.pk, "imported_id": second["results"][0]["id"]})
    assert client.post(approve).data["invited"] is True
