"""backend-B15-r3 F3 (decision 2251): the server says which spaces limit the reader, units switched on or not."""
import pytest

from tests.admin_api.test_member_scope_b15 import World
from tests.groupings.test_groupings_scope import World as GroupedWorld
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _flag(user, space):
    response = authenticated_client(user).get("/api/v1/admin/makerspaces")
    assert response.status_code == 200, response.data
    rows = response.data["results"] if isinstance(response.data, dict) else response.data
    return next(row for row in rows if row["id"] == space.pk)["staff_limited"]


def test_a_unit_limited_manager_is_flagged():
    world = World("r3-flag")
    assert (_flag(world.lead, world.space), _flag(world.boss, world.space)) == (True, False)
    world.space.refresh_from_db()
    world.space.enabled_features = [key for key in world.space.enabled_features if key != "membership.units"]
    world.space.save(update_fields=["enabled_features"])
    # With units switched off there is no unit limit; only a grouping limit still counts (member_unit_scope).
    assert (_flag(world.lead, world.space), _flag(world.boss, world.space)) == (False, False)


def test_a_grouping_limited_lead_is_flagged():
    world = GroupedWorld()
    world.scope_lead(world.north)
    assert _flag(world.lead, world.space) is True
    world.space.refresh_from_db()
    world.space.enabled_features = [key for key in world.space.enabled_features or [] if key != "membership.units"]
    world.space.save(update_fields=["enabled_features"])
    assert _flag(world.lead, world.space) is True
