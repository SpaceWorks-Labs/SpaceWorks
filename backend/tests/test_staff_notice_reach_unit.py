"""D15: who the staff notices are for, checked on the real visibility rule without a database."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.utils import timezone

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


@pytest.mark.parametrize("event", ["backup.space_restore_failed", "encryption.emergency_rekey_started",
                                   "tenant_migration.selfhost_move_status"])
def test_restore_key_and_move_notices_are_for_the_space_manager_only(event):
    assert visible({ACTIONS.MANAGE_MAKERSPACE}, event)
    assert not visible({ACTIONS.VIEW_INVENTORY, ACTIONS.EDIT_INVENTORY}, event)


def test_a_closed_space_gets_its_feed_row_at_once_and_the_inbox_copy_after_the_commit():
    from apps.notifications import emit
    later = []
    with patch("apps.notifications.models.Notification.objects.create") as row, \
            patch("apps.notifications.legacy_inbox.mirror_legacy_staff") as inbox, \
            patch.object(emit.transaction, "on_commit", side_effect=lambda run, **_: later.append(run)), \
            patch.object(emit.transaction, "atomic", nullcontext):
        emit.write_while_closed(SimpleNamespace(pk=3), title="t", level="info", event="backup.done", body="b",
                                url_path="/admin/backup", source_intent="abc")
        assert row.call_args.kwargs["makerspace_id"] == 3 and not inbox.called
        later[0]()
    assert inbox.call_args.kwargs["source_intent"] == "abc"


def test_the_restore_notice_opens_a_page_the_console_has():
    from apps.backup import space_restore_notifications as restore
    tabs = (Path(__file__).resolve().parents[2] / "frontend/src/features/staff/staffTabs.ts").read_text(encoding="utf-8")
    paths = []
    with patch.object(restore, "staff_link", side_effect=lambda _space, tab: paths.append(tab) or tab):
        for stage, code in (("completed", ""), ("failed", "objects_incomplete"), ("failed", "other")):
            restore.content(SimpleNamespace(makerspace=SimpleNamespace(name="Lab"), stage=stage, report={},
                                            error_code=code, snapshot_at=timezone.now()))
    assert len(paths) == 3 and all(f'backups: "{path}"' in tabs for path in paths)


def test_a_frozen_space_gets_no_notice_and_the_action_that_told_it_does_not_fail():
    from apps.notifications import emit
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

    def frozen(*_args, **_kwargs):
        raise SourceMigrationGateClosed("frozen", purpose="migration", source_state="quiesced")

    with patch("apps.makerspaces.platform.module_enabled", return_value=True), \
            patch("apps.integrations.notification_catalog_sources.emit_live", return_value=True), \
            patch.object(emit, "makerspace_write_boundary", side_effect=frozen) as boundary, \
            patch.object(emit.transaction, "on_commit", side_effect=lambda run, **_: run()), \
            patch("apps.notifications.models.Notification.objects.create") as row:
        emit.emit_notification(SimpleNamespace(pk=3), title="t", event="platform.sender_changed")
    assert boundary.call_args.args == ((3,),) and boundary.call_args.kwargs == {"role": "write"}
    assert not row.called


def test_a_frozen_space_gets_no_inbox_copy_of_a_row_written_while_closed():
    from apps.notifications import emit, legacy_inbox
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    members = [SimpleNamespace(user=SimpleNamespace(pk=1))]

    def frozen(_pk):
        raise SourceMigrationGateClosed("frozen", purpose="migration", source_state="quiesced")

    with patch("apps.notifications.models.Notification.objects.create") as row, \
            patch.object(emit.transaction, "on_commit", side_effect=lambda run, **_: run()), \
            patch.object(emit.transaction, "atomic", nullcontext), \
            patch.object(legacy_inbox.MakerspaceMembership, "staff_tracks"), \
            patch.object(legacy_inbox.rbac, "scope_for_scheduled_work",
                         return_value=SimpleNamespace(select_related=lambda *_: members)), \
            patch("apps.integrations.notification_catalog.is_notification_enabled", return_value=True), \
            patch.object(legacy_inbox, "tenant_write", side_effect=frozen) as gate, \
            patch.object(legacy_inbox.NotificationInboxRow.objects, "get_or_create") as inbox:
        emit.write_while_closed(SimpleNamespace(pk=3), title="t", level="info", event="tenant_migration.x",
                                body="b", url_path="", source_intent="abc")
    assert row.called and gate.called and not inbox.called
