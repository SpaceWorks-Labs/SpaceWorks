"""MEMBER-FINISH-B (1221): who may edit, hand over or decline a lost-and-found item, on a real item.

Staff holding no lost-and-found action (an Inventory Manager) and a plain member of the space are refused 403
`permission_denied` on the item edit, the hand-over and the claim decline, and nothing changes. The home control is the
space's own admin, for whom the same calls are open.
"""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.models_lost_found import LostFoundItem
from tests.accounts.account_factories import make_staff
from tests.comp4.test_lost_found import log, staff, world  # noqa: F401  (world is a fixture)
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def test_staff_without_the_action_and_a_plain_member_are_refused_403_on_item_edit_hand_over_and_decline(world):  # noqa: F811
    space, _admin, client, _member, member_client = world
    pk = log(client, space).data["id"]
    LostFoundItem.objects.filter(pk=pk).update(details="Size M")
    reader = authenticated_client(make_staff(space, username="lf-fb-reader", role_slug="inventory_manager"))
    calls = (("patch", "admin-lost-found-item", {"details": "Hijacked"}), ("post", "admin-lost-found-claim", {}),
             ("post", "admin-lost-found-claim-decline", {}))
    audits = AuditLog.objects.count()
    for who in (reader, member_client):
        for verb, name, body in calls:
            refused = getattr(who, verb)(staff(name, space, pk), body, format="json")
            assert (refused.status_code, refused.data["code"]) == (403, "permission_denied"), (name, refused.data)
    item = LostFoundItem.objects.get(pk=pk)
    assert (item.status, item.details) == ("found", "Size M") and AuditLog.objects.count() == audits
    home = client.patch(staff("admin-lost-found-item", space, pk), {"details": "Size L"}, format="json")
    assert home.status_code == 200 and LostFoundItem.objects.get(pk=pk).details == "Size L"
