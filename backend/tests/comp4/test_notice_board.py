"""Decision 980 (COMP-4): the space notice board, end to end, refusals included."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_notices import SpaceNotice, SpaceNoticeDismissal
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def admin_url(space, pk=None):
    name = "admin-space-notice" if pk else "admin-space-notices"
    kwargs = {"makerspace_id": space.pk, **({"pk": pk} if pk else {})}
    return reverse(name, kwargs=kwargs)


def member_url(space, pk=None):
    if pk:
        return reverse("member-space-notice-dismiss", kwargs={"makerspace_id": space.pk, "pk": pk})
    return reverse("member-space-notices", kwargs={"makerspace_id": space.pk})


def public_url(space):
    return reverse("public-space-notices", kwargs={"makerspace_slug": space.slug})


@pytest.fixture
def world():
    space = live_space("notice-space", MODULE_KEYS)
    admin = make_staff(space, username="notice-admin")
    member = make_member(space, username="notice-member")
    return space, admin, authenticated_client(admin), member, authenticated_client(member)


def post(client, space, **body):
    return client.post(admin_url(space), {"title": "Laser down", **body}, format="json")


def test_staff_post_edit_remove_are_audited_and_history_keeps_removed(world):
    space, admin, client, _, _ = world
    created = post(client, space, body="Back Friday", pinned=True, link_url="https://example.org/status",
                   link_label="Status")
    assert created.status_code == 201, created.content
    pk = created.data["id"]
    assert created.data["status"] == "live" and created.data["pinned"] is True
    edited = client.patch(admin_url(space, pk), {"body": "Back Monday"}, format="json")
    assert edited.status_code == 200 and edited.data["body"] == "Back Monday"
    removed = client.delete(admin_url(space, pk))
    assert removed.status_code == 200 and removed.data["status"] == "removed"
    history = client.get(admin_url(space))
    assert [row["status"] for row in history.data["results"]] == ["removed"]
    assert SpaceNotice.objects.filter(pk=pk).exists()  # never deleted
    actions = list(AuditLog.objects.filter(makerspace=space, action__startswith="notice.").values_list("action", flat=True))
    assert {"notice.posted", "notice.updated", "notice.removed"} <= set(actions)
    assert client.patch(admin_url(space, pk), {"body": "x"}, format="json").status_code == 400  # removed: no edits


def test_audit_never_carries_the_notice_text(world):
    space, _, client, _, _ = world
    post(client, space, title="Secret plan title", body="Private body text")
    for row in AuditLog.objects.filter(makerspace=space, action__startswith="notice."):
        assert "Secret plan title" not in str(row.meta) and "Private body text" not in str(row.meta)


def test_validation_refusals(world):
    space, _, client, _, _ = world
    now = timezone.now()
    ends_early = post(client, space, starts_at=now.isoformat(), ends_at=(now - timedelta(hours=1)).isoformat())
    assert ends_early.status_code == 400 and "ends_at" in ends_early.data
    assert post(client, space, link_label="Go").status_code == 400  # a label needs a link
    assert post(client, space, link_url="javascript:alert(1)").status_code == 400
    assert client.post(admin_url(space), {"body": "no title"}, format="json").status_code == 400


def test_staff_without_the_action_get_403_and_outsiders_404(world):
    space, _, _, _, _ = world
    reader = make_staff(space, username="notice-reader", role_slug="inventory_manager")
    assert authenticated_client(reader).post(admin_url(space), {"title": "x"}, format="json").status_code == 403
    other = live_space("notice-other", MODULE_KEYS)
    outsider = authenticated_client(make_staff(other, username="notice-outsider"))
    assert outsider.get(admin_url(space)).status_code in (403, 404)
    assert outsider.post(admin_url(space), {"title": "x"}, format="json").status_code in (403, 404)


def test_switch_or_module_off_is_404_everywhere_and_data_is_kept(world):
    space, _, client, member, member_client = world
    assert post(client, space, audience="public").status_code == 201
    space.enabled_features = [f for f in space.enabled_features if f != "notifications.notice_board"]
    space.save()
    assert client.get(admin_url(space)).status_code == 404
    assert member_client.get(member_url(space)).status_code == 404
    assert authenticated_client(member).get(public_url(space)).status_code == 200  # public route answers...
    assert authenticated_client(member).get(public_url(space)).data == []  # ...with nothing
    assert SpaceNotice.objects.filter(makerspace=space).count() == 1


def test_member_sees_only_live_undismissed_and_dismissal_is_personal(world):
    space, admin, client, member, member_client = world
    now = timezone.now()
    live = post(client, space, title="Live").data["id"]
    pinned = post(client, space, title="Pinned", pinned=True).data["id"]
    post(client, space, title="Future", starts_at=(now + timedelta(days=1)).isoformat())
    expired = post(client, space, title="Old", starts_at=(now - timedelta(days=3)).isoformat(),
                   ends_at=(now - timedelta(days=1)).isoformat())
    gone = post(client, space, title="Removed").data["id"]
    client.delete(admin_url(space, gone))
    assert expired.status_code == 201
    listing = member_client.get(member_url(space))
    assert [row["title"] for row in listing.data] == ["Pinned", "Live"]  # pinned first
    assert all(row["label"] == "space_notice" for row in listing.data)
    assert member_client.post(member_url(space, live)).status_code == 204
    assert member_client.post(member_url(space, live)).status_code == 204
    removed = member_client.post(member_url(space, gone))
    missing = member_client.post(member_url(space, gone + 1))
    assert (removed.status_code, removed.data["code"]) == (404, "not_found")
    assert (missing.status_code, missing.data) == (404, removed.data)
    assert [row["title"] for row in member_client.get(member_url(space)).data] == ["Pinned"]
    other = make_member(space, username="notice-member-two")
    assert len(authenticated_client(other).get(member_url(space)).data) == 2  # not dismissed for anyone else
    assert SpaceNoticeDismissal.objects.filter(notice_id=live, user=member).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="notice.dismissed", actor=member).count() == 1
    assert pinned


def test_non_members_and_other_spaces_cannot_read_the_member_board(world):
    space, _, client, member, _ = world
    post(client, space)
    stranger = make_member(live_space("notice-elsewhere", MODULE_KEYS), username="notice-stranger")
    assert authenticated_client(stranger).get(member_url(space)).status_code == 404
    from rest_framework.test import APIClient
    assert APIClient().get(member_url(space)).status_code in (401, 403)


def test_public_page_shows_only_live_public_notices(world):
    space, _, client, _, _ = world
    post(client, space, title="For everyone", audience="public")
    post(client, space, title="Members only", audience="members")
    post(client, space, title="Scheduled", audience="public",
         starts_at=(timezone.now() + timedelta(days=2)).isoformat())
    from rest_framework.test import APIClient
    response = APIClient().get(public_url(space))
    assert response.status_code == 200
    assert [row["title"] for row in response.data] == ["For everyone"]
    assert set(response.data[0]) == {"id", "label", "title", "body", "link_url", "link_label", "pinned",
                                     "starts_at", "ends_at", "has_image", "image_alt"}  # no author, no audit fields
    assert APIClient().get(reverse("public-space-notices", kwargs={"makerspace_slug": "no-such-space"})).status_code == 404


def test_a_new_pinned_notice_is_announced_once_through_the_broadcast_channel(world, monkeypatch):
    space, _, client, member, _ = world
    sent = []
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast",
                        lambda broadcast, *, user_id, segment, **_more: sent.append((broadcast.pk, user_id)))
    unpinned = post(client, space, pinned=False)
    assert sent == [] and unpinned.data["announced_at"] is None
    created = post(client, space, pinned=True, body="Read this")
    assert created.data["announced_at"] is not None
    assert member.pk in {user_id for _, user_id in sent}
    assert MemberBroadcast.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="notice.announced").count() == 1
    count = len(sent)
    client.patch(admin_url(space, created.data["id"]), {"pinned": False}, format="json")
    client.patch(admin_url(space, created.data["id"]), {"pinned": True}, format="json")
    assert len(sent) == count  # re-pinning never announces twice
    # Pinning an existing unpinned notice announces it.
    client.patch(admin_url(space, unpinned.data["id"]), {"pinned": True}, format="json")
    assert len(sent) > count


def test_announcement_failure_never_undoes_the_post(world, monkeypatch):
    space, _, client, _, _ = world

    def boom(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast", boom)
    created = post(client, space, pinned=True)
    assert created.status_code == 201 and created.data["announced_at"] is None
    assert SpaceNotice.objects.filter(pk=created.data["id"]).exists()
