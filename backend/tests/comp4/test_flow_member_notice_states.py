"""FLOW-MEMBER (decision 1139): space notices edited, removed and dismissed in each state.

States: scheduled (starts later), live, ended (ends passed), removed. A removed notice cannot be edited; removing
twice keeps the first stamp; dismissing a notice the member cannot see is 404 and stores nothing.
"""
from datetime import timedelta

import pytest
from rest_framework.test import APIClient
from django.utils import timezone

from apps.audit.models import AuditLog
from tests.return_helpers import authenticated_client
from apps.notifications.models_notices import SpaceNotice, SpaceNoticeDismissal
from tests.comp4.test_notice_board import admin_url, member_url, post, world  # noqa: F401

pytestmark = [pytest.mark.django_db]


def _states(client, space):
    now = timezone.now()
    ids = {
        "live": post(client, space, title="Live").data["id"],
        "scheduled": post(client, space, title="Later", starts_at=(now + timedelta(days=2)).isoformat()).data["id"],
        "ended": post(client, space, title="Old", starts_at=(now - timedelta(days=3)).isoformat(),
                      ends_at=(now - timedelta(days=1)).isoformat()).data["id"],
    }
    gone = post(client, space, title="Gone").data["id"]
    assert client.delete(admin_url(space, gone)).status_code == 200
    ids["removed"] = gone
    return ids


def test_patch_in_each_state_edits_live_scheduled_and_ended_and_refuses_removed(world):  # noqa: F811
    space, _admin, client, _m, _mc = world
    ids = _states(client, space)
    for state in ("live", "scheduled", "ended"):
        edited = client.patch(admin_url(space, ids[state]), {"body": f"edited {state}"}, format="json")
        assert edited.status_code == 200 and edited.data["body"] == f"edited {state}", state
    refused = client.patch(admin_url(space, ids["removed"]), {"body": "nope"}, format="json")
    assert refused.status_code == 400
    assert SpaceNotice.objects.get(pk=ids["removed"]).body != "nope"
    now = timezone.now()
    extended = client.patch(admin_url(space, ids["ended"]), {"ends_at": (now + timedelta(days=1)).isoformat()}, format="json")
    assert extended.status_code == 200 and extended.data["status"] == "live"  # extending an ended notice revives it
    backwards = client.patch(admin_url(space, ids["live"]),
                             {"starts_at": (now + timedelta(days=5)).isoformat(),
                              "ends_at": (now + timedelta(days=4)).isoformat()}, format="json")
    assert backwards.status_code == 400


def test_removing_twice_is_200_and_keeps_the_first_stamp_and_audit_entry(world):  # noqa: F811
    space, admin, client, _m, _mc = world
    ids = _states(client, space)
    assert client.delete(admin_url(space, ids["live"])).status_code == 200
    first = SpaceNotice.objects.get(pk=ids["live"])
    again = client.delete(admin_url(space, ids["live"]))
    assert again.status_code == 200 and again.data["status"] == "removed"
    second = SpaceNotice.objects.get(pk=ids["live"])
    assert second.removed_at == first.removed_at and second.removed_by_id == admin.pk
    assert AuditLog.objects.filter(makerspace=space, action="notice.removed", target_id=str(ids["live"])).count() == 1
    assert client.delete(admin_url(space, ids["ended"])).status_code == 200  # an ended notice can still be removed
    assert client.delete(admin_url(space, ids["scheduled"])).status_code == 200


def test_dismissing_a_notice_the_member_cannot_see_is_404_and_stores_nothing(world):  # noqa: F811
    space, _admin, client, member, mclient = world
    ids = _states(client, space)
    for state in ("scheduled", "ended", "removed"):
        assert mclient.post(member_url(space, ids[state])).status_code == 404, state
    assert not SpaceNoticeDismissal.objects.exists()
    assert mclient.post(member_url(space, ids["live"])).status_code == 204
    assert SpaceNoticeDismissal.objects.filter(user=member).count() == 1


def test_member_and_anonymous_cannot_edit_or_remove_and_nothing_changes(world):  # noqa: F811
    space, _admin, client, _member, mclient = world
    ids = _states(client, space)
    from tests.accounts.account_factories import make_staff
    reader = authenticated_client(make_staff(space, username="fm-notice-reader", role_slug="inventory_manager"))
    # A staff role without manage_members is 403; an ordinary member is concealed as 404; anonymous is 401.
    for caller, expected in ((reader, 403), (mclient, 404), (APIClient(), 401)):
        assert caller.patch(admin_url(space, ids["live"]), {"body": "x"}, format="json").status_code == expected
        assert caller.delete(admin_url(space, ids["live"])).status_code == expected
    notice = SpaceNotice.objects.get(pk=ids["live"])
    assert notice.removed_at is None and notice.body != "x"
