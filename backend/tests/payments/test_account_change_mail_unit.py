"""Decision 2425: the changed-payment-account warning also goes by mail, whatever the reader has switched off."""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone

from apps.integrations.delivery_sources import SOURCES
from apps.notifications import legacy_inbox
from apps.payments import account_change_mail as mail
from apps.payments import account_change_notice as notice


def _user(pk, *, confirmed=True, days=30):
    return SimpleNamespace(pk=pk, email=f"u{pk}@example.test", email_verified_at=confirmed or None,
                           held_since=timezone.now() - timedelta(days=days))


def _recipients(managers, admins, actor=None):
    with patch.object(mail, "_manager_accounts", return_value=managers), \
            patch.object(mail, "_platform_admins", return_value=admins):
        return [user.pk for user in mail.recipients("space", actor)]


def test_every_manager_with_a_confirmed_address_is_mailed():
    assert _recipients([_user(1), _user(2), _user(3, confirmed=False)], [_user(9)], _user(1)) == [1, 2]


@pytest.mark.parametrize("managers", [
    [], [_user(1)],  # nobody, or only the person who made the change
    [_user(1), _user(2, confirmed=False)], [_user(1), _user(2, days=6)],  # no other one who counts
])
def test_the_platform_administrators_are_mailed_without_another_settled_manager(managers):
    assert 9 in _recipients(managers, [_user(9)], _user(1))


def test_another_manager_of_a_week_keeps_it_inside_the_space():
    assert _recipients([_user(2, days=8)], [_user(9)], _user(1)) == [2]
    assert _recipients([_user(2, days=8)], [_user(9)]) == [2]  # a platform change has no actor


@pytest.mark.parametrize("kind", sorted(mail.DETAILS))
def test_a_changed_payment_detail_is_named_by_kind_only(kind):
    receipt = SimpleNamespace(actor=None, meta={"provider": kind, "by": "platform"},
                              created_at=datetime(2027, 1, 1, tzinfo=dt_timezone.utc))
    with patch("apps.makerspaces.local_time.to_local", return_value=receipt.created_at):
        _, body = mail._text(SimpleNamespace(name="Tinker Lab"), receipt, None)
    assert mail.DETAILS[kind] in body and "change your password" in body


def test_a_platform_key_change_asks_nothing_of_the_manager_account():
    receipt = SimpleNamespace(actor=None, meta={"provider": "connect", "by": "platform"},
                              created_at=datetime(2027, 1, 1, tzinfo=dt_timezone.utc))
    with patch("apps.makerspaces.local_time.to_local", return_value=receipt.created_at):
        _, body = mail._text(SimpleNamespace(name="Tinker Lab"), receipt, None)
    assert "ask the platform operator" in body and "change your password" not in body


def test_each_billing_detail_that_moved_is_told_and_nothing_else():
    row = SimpleNamespace(makerspace_id=4, upi_vpa="a@bank", upi_payee_name="Lab", payment_instructions="", footer="")
    before = notice.billing_snapshot(row)
    row.upi_vpa, row.footer = "b@bank", "Pay here"
    with patch.object(notice, "space_account_changed") as told:
        notice.billing_saved(before, row, "actor")
        notice.billing_saved(notice.billing_snapshot(row), row, "actor")
    assert [call.args for call in told.call_args_list] == [(4, "actor", "upi"), (4, "actor", "footer")]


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
                              created_at=datetime(2027, 1, 1, 9, 30, tzinfo=dt_timezone.utc))
    with patch("apps.makerspaces.local_time.to_local", return_value=receipt.created_at), \
            patch.object(mail, "namer", return_value=lambda user, name: name) as asked:
        subject, body = mail._text(SimpleNamespace(pk=4, name="Tinker Lab"), receipt, "reader")
    assert asked.call_args.args[:2] == ("reader", 4)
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


def test_the_managers_are_read_from_the_staff_memberships():
    """The default manager lists members only, where nobody holds a staff role."""
    row = SimpleNamespace(user=SimpleNamespace(pk=3), pk=8, user_id=3)
    with patch.object(mail.MakerspaceMembership, "staff_tracks") as staff, patch.object(mail, "_held_since") as since:
        staff.filter.return_value.select_related.return_value.order_by.return_value = [row]
        people = mail._manager_accounts("space")
    assert people == [row.user] and people[0].held_since is since.return_value


def test_a_reader_who_may_not_know_the_actor_reads_a_colleague():
    actor = SimpleNamespace(display_name="Asha", get_username=lambda: "asha")
    receipt = SimpleNamespace(actor=actor, meta={"provider": "razorpay", "by": "user"},
                              created_at=datetime(2027, 1, 1, tzinfo=dt_timezone.utc))
    with patch("apps.makerspaces.local_time.to_local", return_value=receipt.created_at), \
            patch.object(mail, "namer", return_value=lambda user, name: "A colleague"):
        _, body = mail._text(SimpleNamespace(pk=4, name="Tinker Lab"), receipt, "reader")
    assert "A colleague" in body and "Asha" not in body
