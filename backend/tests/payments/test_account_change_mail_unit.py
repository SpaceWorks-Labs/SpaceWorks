"""Decision 2425: the changed-payment-account warning also goes by mail, whatever the reader has switched off."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from apps.integrations.delivery_sources import SOURCES
from apps.notifications import legacy_inbox
from apps.payments import account_change_mail as mail
from apps.payments import account_change_notice as notice


def _user(pk, *, confirmed=True):
    return SimpleNamespace(pk=pk, email=f"u{pk}@example.test", email_verified_at=confirmed or None)


def _recipients(managers, admins):
    with patch.object(mail, "_manager_accounts", return_value=managers), \
            patch.object(mail, "_platform_admins", return_value=admins):
        return [user.pk for user in mail.recipients("space")]


def test_every_manager_with_a_confirmed_address_is_mailed():
    assert _recipients([_user(1), _user(2), _user(3, confirmed=False)], [_user(9)]) == [1, 2]


def test_with_at_most_one_manager_the_platform_administrators_are_mailed_too():
    assert _recipients([_user(1)], [_user(9)]) == [1, 9]
    assert _recipients([], [_user(9)]) == [9]


def test_one_mail_per_reader_hangs_on_one_receipt():
    actor, space = SimpleNamespace(pk=1), SimpleNamespace(pk=4)
    with patch.object(mail, "recipients", return_value=[_user(1), _user(2)]), \
            patch.object(mail.audit, "record") as record, \
            patch("apps.integrations.platform_mail_intents.queue") as queued:
        mail._queue_space(space, actor, "user", "stripe")
    record.assert_called_once_with(actor, mail.ACTION, target=space, meta={"provider": "stripe", "by": "user"})
    assert [call.args[1].pk for call in queued.call_args_list] == [1, 2]
    assert {call.kwargs["source_kind"] for call in queued.call_args_list} == {mail.SOURCE}
    assert mail.SOURCE in SOURCES


def test_the_mail_says_what_when_and_who_and_what_to_do_and_no_key():
    actor = SimpleNamespace(display_name="Asha", get_username=lambda: "asha")
    receipt = SimpleNamespace(actor=actor, meta={"provider": "razorpay", "by": "user"},
                              created_at=datetime(2027, 1, 1, 9, 30, tzinfo=timezone.utc))
    with patch("apps.makerspaces.local_time.to_local", return_value=receipt.created_at):
        subject, body = mail._text(SimpleNamespace(name="Tinker Lab"), receipt)
    for part in ("Asha", "Razorpay", "Tinker Lab", "2027", "UTC", "change your password"):
        assert part in body
    assert subject and "key_secret" not in body


def test_a_change_queues_the_mail_in_the_change_and_the_app_notice_after_it():
    later = []
    with patch.object(notice.account_change_mail, "queue") as queued, patch.object(notice, "open_spaces"), \
            patch.object(notice, "tell_spaces") as told, \
            patch.object(notice.transaction, "on_commit", side_effect=lambda run, **_: later.append(run)):
        notice.space_account_changed(4, None, "connect")
        queued.assert_called_once_with({"pk": 4}, None, "stripe", "connect")
        told.assert_not_called()
        later[0]()
    assert told.call_args.kwargs["required"] is True


def test_a_failed_mail_never_undoes_the_change():
    with patch.object(mail.Makerspace, "objects") as spaces:
        spaces.filter.side_effect = ValueError("broken")
        mail.queue({"pk": 4}, None, "platform", "hosting")
    spaces.filter.assert_called_once_with(pk=4)


def _mirror(required):
    """One Space Manager who muted the category; returns the staff asked for and the rows written."""
    staff = MagicMock()
    with patch.object(legacy_inbox, "rbac") as scope, patch.object(legacy_inbox, "tenant_write"), \
            patch.object(legacy_inbox, "NotificationInboxRow") as rows, \
            patch.object(legacy_inbox, "personal_enabled", return_value=False), \
            patch.object(legacy_inbox, "legacy_staff_feed_space"), \
            patch.object(legacy_inbox, "transaction"), \
            patch.object(legacy_inbox.MakerspaceMembership, "staff_tracks") as tracks, \
            patch("apps.notifications.legacy_feed_scope.event_visible", return_value=True), \
            patch("apps.integrations.notification_catalog.is_notification_enabled", return_value=False):
        scope.scope_for_scheduled_work.return_value.select_related.return_value = staff
        staff.__iter__.return_value = [SimpleNamespace(user=SimpleNamespace(pk=7))]
        rows.objects.get_or_create.return_value = (None, False)
        legacy_inbox.mirror_legacy_staff(
            SimpleNamespace(pk=4), {"event": "platform.payment_account_changed", "title": "t", "body": "b",
                                    "url_path": ""}, required=required)
        return tracks.filter.call_args, rows.objects.get_or_create.call_count


def test_no_switch_and_no_mute_hides_the_in_app_warning():
    asked, written = _mirror(required=True)
    assert "receives_notifications" not in asked.kwargs and written == 1
    asked, written = _mirror(required=False)
    assert asked is None and written == 0  # the category is off, so nobody is even looked up
