"""backend-B09 F2 (decision 2199): people on the accountability page are the staff member's unit (PostgreSQL)."""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.hardware_requests.models import RequesterAccountability
from tests.admin_api.test_member_scope_b15 import World
from tests.operations.test_anonymous_requester_isolation import _issued_request, _product
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_unit_limited_manager_sees_only_their_units_people():
    world = World("b09-acct")
    product = _product(world.space)
    for membership in (world.near, world.far):
        user = membership.user
        user.access_status = User.AccessStatus.RESTRICTED
        user.save(update_fields=["access_status"])
        RequesterAccountability.objects.create(
            makerspace=world.space, requester=user, request=_issued_request(world.space, product, user),
            issue_type="damaged", quantity=1, created_by=world.boss)
    url = reverse("accountability-dashboard", kwargs={"makerspace_id": world.space.pk})

    narrowed = authenticated_client(world.lead).get(url).json()
    everything = authenticated_client(world.boss).get(url).json()

    for key in ("repeat_offenders", "restrictions"):
        assert [row["requester_id"] for row in narrowed[key]] == [world.near.user_id], key
        assert {row["requester_id"] for row in everything[key]} == {world.near.user_id, world.far.user_id}, key
    assert narrowed["meta"]["scope"] == "in_scope_members"
    assert "meta" not in everything
