from datetime import timedelta
from unittest.mock import MagicMock, Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.email_preferences import unsubscribe_token
from apps.notifications import notices
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_inbox import MemberNotificationPreference
from apps.notifications.models_notices import SpaceNotice, SpaceNoticeDismissal
from tests.comp4.test_notice_board import admin_url, member_url, post, world  # noqa: F401
from tests.notifications.test_broadcasts import world as preference_world

pytestmark = pytest.mark.django_db


def test_live_notice_dismissal_is_idempotent(world):
    space, _, staff_client, member, member_client = world
    created = post(staff_client, space)
    assert created.status_code == 201
    pk = created.data["id"]

    assert member_client.post(member_url(space, pk)).status_code == 204
    assert member_client.post(member_url(space, pk)).status_code == 204
    assert SpaceNoticeDismissal.objects.filter(notice_id=pk, user=member).count() == 1
    assert AuditLog.objects.filter(makerspace=space, actor=member, action="notice.dismissed").count() == 1


def test_pinned_broadcast_reaches_member_after_old_cap(world, monkeypatch):
    space, actor, client, _, _ = world
    eligible = range(1, 2002)
    recipients = MagicMock()
    recipients.order_by.return_value = recipients
    recipients.values_list.return_value = recipients
    recipients.iterator.return_value = iter(eligible)
    recipients.__getitem__.side_effect = eligible.__getitem__
    send = Mock()
    segment_members = Mock(return_value=recipients)
    monkeypatch.setattr("apps.notifications.broadcasts.segment_members", segment_members)
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast", send)

    response = post(client, space, pinned=True)

    assert response.status_code == 201
    segment_members.assert_called_once_with(space, {}, actor=actor)
    assert [call.kwargs["user_id"] for call in send.call_args_list] == list(eligible)
    assert AuditLog.objects.get(makerspace=space, action="notice.announced").meta["recipient_count"] == len(eligible)


@pytest.mark.parametrize("state", ["ended", "removed"])
def test_pin_announcements_ignore_non_live_notices(world, monkeypatch, state):
    space, actor, client, _, _ = world
    send = Mock()
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast", send)
    now = timezone.now()
    if state == "ended":
        response = post(client, space, pinned=True, starts_at=(now - timedelta(days=2)).isoformat(),
                        ends_at=(now - timedelta(days=1)).isoformat())
        assert response.status_code == 201
        row = SpaceNotice.objects.get(pk=response.data["id"])
    else:
        row = SpaceNotice.objects.create(
            makerspace=space, created_by=actor, title="Removed notice", pinned=True,
            starts_at=now - timedelta(hours=1), removed_at=now,
        )
        from apps.tenant_migration.gate_runtime import tenant_write
        with tenant_write(space.pk):
            notices._announce_if_due(actor, space, row, now)

    send.assert_not_called()
    assert not MemberBroadcast.objects.filter(makerspace=space).exists()
    assert row.announced_at is None


def test_rolled_back_announcement_clears_in_memory_timestamp(world, monkeypatch, caplog):
    space, _, client, _, _ = world
    real_record = notices.audit.record

    def record(actor, action, **kwargs):
        if action == "notice.announced":
            raise RuntimeError("audit unavailable")
        return real_record(actor, action, **kwargs)

    monkeypatch.setattr(notices.audit, "record", record)
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast", Mock())
    response = post(client, space, pinned=True)

    assert response.status_code == 201
    assert response.data["announced_at"] is None
    assert not MemberBroadcast.objects.filter(makerspace=space).exists()
    assert any(row.message == "space_notice_announce_failed" and row.exc_info for row in caplog.records)


def test_signed_email_opt_out_survives_editor_being_turned_off():
    space, _, member = preference_world("line-unsubscribe")
    token = unsubscribe_token(space.pk, member.pk, "members")
    space.enabled_features.remove("notifications.member_preferences")
    space.save(update_fields=["enabled_features"])
    response = APIClient().post(f"/api/v1/notifications/unsubscribe/{token}",
                                "List-Unsubscribe=One-Click", content_type="application/x-www-form-urlencoded")

    assert response.status_code == 200
    preference = MemberNotificationPreference.objects.get(
        makerspace=space, user=member, feature="members", channel="email",
    )
    assert preference.enabled is False


def test_patch_cannot_leave_notice_link_label_without_url(world):
    space, _, client, _, _ = world
    created = post(client, space, link_url="https://example.test/notice", link_label="More")
    assert created.status_code == 201
    pk = created.data["id"]
    response = client.patch(admin_url(space, pk), {"link_url": ""}, format="json")

    assert response.status_code == 400
    assert response.data["link_label"].code == "invalid"
    assert SpaceNotice.objects.get(pk=pk).link_url == "https://example.test/notice"
