"""D15: who the staff notices are for, checked on the real visibility rule without a database."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.accounts import rbac
from apps.notifications import legacy_feed_scope as scope

ACTIONS = rbac.Action


def visible(actions, event):
    with patch.object(scope.rbac, "effective_actions", return_value=set(actions)):
        return scope.event_visible(object(), 1, event)


@pytest.mark.parametrize("event", ["platform.payment_account_changed", "platform.sender_changed",
                                   "reports.schedule_paused", "reports.recipients_dropped"])
def test_space_notices_are_for_the_space_manager_only(event):
    assert visible({ACTIONS.MANAGE_MAKERSPACE}, event)
    assert not visible({ACTIONS.VIEW_INVENTORY, ACTIONS.EDIT_INVENTORY, ACTIONS.MANAGE_PRINTING}, event)


def test_a_repair_manager_reads_the_repair_row_in_the_old_feed():
    with patch("apps.machines.role_scope.manage_scope_for") as reach:
        assert visible({ACTIONS.VIEW_INVENTORY, ACTIONS.EDIT_INVENTORY}, "maintenance.message_not_sent")
        assert not visible({ACTIONS.VIEW_INVENTORY}, "maintenance.message_not_sent")
        assert not visible({ACTIONS.VIEW_INVENTORY, ACTIONS.MANAGE_MACHINES},
                           "maintenance.message_not_sent")  # a reach narrower than the space stays closed
    assert reach.called


def mirrored(readers):
    """Who `mirror_legacy_staff` writes an inbox row for, with the database replaced by stubs."""
    from apps.notifications import legacy_inbox
    members = [SimpleNamespace(user=SimpleNamespace(pk=pk)) for pk in (1, 2)]
    queryset = SimpleNamespace(select_related=lambda *_: members)
    payload = {"event": "maintenance.message_not_sent", "title": "t", "body": "b", "url_path": "/admin/repairs"}
    with patch.object(legacy_inbox.MakerspaceMembership, "staff_tracks"), \
            patch.object(legacy_inbox.rbac, "scope_for_scheduled_work", return_value=queryset), \
            patch.object(legacy_inbox, "tenant_write", return_value=nullcontext()), \
            patch.object(legacy_inbox, "personal_enabled", return_value=True) as personal, \
            patch.object(legacy_inbox, "legacy_staff_feed_space") as floor, \
            patch("apps.integrations.notification_catalog.is_notification_enabled", return_value=True), \
            patch.object(legacy_inbox.NotificationInboxRow.objects, "get_or_create", return_value=(None, False)) as write:
        legacy_inbox.mirror_legacy_staff(SimpleNamespace(pk=1), payload, readers=readers, family="maintenance")
    assert not floor.called and personal.call_args.args[2] == "maintenance"
    return [call.kwargs["user"].pk for call in write.call_args_list]


def test_named_readers_get_the_inbox_copy_and_nobody_else():
    assert mirrored(lambda user: user.pk == 2) == [2]
