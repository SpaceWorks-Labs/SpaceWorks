"""GAP-MEMBER3 (decisions 1150, 1169): lost-and-found routes with the switch off, and foreign items.

Reuses the COMP-4 world. Closed = the capability is off (every write is the exact 404 and the data is kept);
an item of another space under this space's URL answers byte-identically to a missing item.
"""
import pytest

from apps.makerspaces.models_lost_found import LostFoundItem
from tests.comp4.test_lost_found import log, member_claim, staff, world  # noqa: F401  (world is a fixture)
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.accounts.account_factories import make_staff
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def test_every_lost_found_write_is_404_while_the_switch_is_off_and_nothing_changes(world):  # noqa: F811
    space, _admin, client, _member, member_client = world
    pk = log(client, space).data["id"]
    space.enabled_features = [f for f in space.enabled_features if f != "membership.lost_found"]
    space.save()
    calls = (("post", staff("admin-lost-found", space), {"description": "x"}),
             ("patch", staff("admin-lost-found-item", space, pk), {"details": "x"}),
             ("post", staff("admin-lost-found-claim", space, pk), {"claimed_by_name": "x"}),
             ("post", staff("admin-lost-found-claim-decline", space, pk), {}),
             ("post", staff("admin-lost-found-dispose", space, pk), {}))
    for verb, url, body in calls:
        response = getattr(client, verb)(url, body, format="json")
        assert response.status_code == 404, url
    assert member_client.post(member_claim(space, pk), {}, format="json").status_code == 404
    item = LostFoundItem.objects.get(pk=pk)
    assert (item.status, item.details) == ("found", "")
    assert LostFoundItem.objects.count() == 1


def test_an_item_of_another_space_answers_exactly_like_a_missing_item_on_every_item_route(world):  # noqa: F811
    space, _admin, client, _member, _member_client = world
    other = live_space("lf-foreign-space", MODULE_KEYS)
    other_client = authenticated_client(make_staff(other, username="lf-foreign-admin"))
    theirs = log(other_client, other).data["id"]
    for verb, name, body in (("patch", "admin-lost-found-item", {"details": "x"}), ("post", "admin-lost-found-claim", {"claimed_by_name": "x"}),
                             ("post", "admin-lost-found-claim-decline", {}), ("post", "admin-lost-found-dispose", {})):
        missing = getattr(client, verb)(staff(name, space, 999999), body, format="json")
        foreign = getattr(client, verb)(staff(name, space, theirs), body, format="json")
        assert missing.status_code == foreign.status_code == 404, name
        assert missing.data == foreign.data, name
    assert LostFoundItem.objects.get(pk=theirs).status == "found"
