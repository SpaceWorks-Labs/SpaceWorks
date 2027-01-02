"""Decision 2355: a changed deployment or organization sender tells the spaces it serves, once, without secrets."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.integrations import sender_change_notice as notice
from apps.integrations.models import OrganizationEmailSender, PlatformEmailSettings
from apps.makerspaces import servability


def test_only_a_real_change_of_sender_counts():
    fields = notice.SENDERS["integrations.PlatformEmailSettings"][1]
    old = PlatformEmailSettings(smtp_host="mail.a", smtp_password="")
    assert not notice.changed(old, PlatformEmailSettings(smtp_host="mail.a", smtp_password=""), fields)
    assert notice.changed(old, PlatformEmailSettings(smtp_host="mail.b"), fields)
    assert not notice.changed(None, PlatformEmailSettings(), fields)  # an untouched new row tells nobody
    assert notice.changed(None, OrganizationEmailSender(sender_name="Guild"), ("sender_name", "reply_to"))


def test_saving_is_watched_for_every_listed_sender():
    from django.db.models.signals import post_save

    for label in notice.SENDERS:
        model = __import__("django.apps").apps.apps.get_model(label)
        assert notice._announce in post_save._live_receivers(model)[0], label


def _boundary(space_id, **kwargs):
    return nullcontext(space_id != 3)  # space 3 is frozen for a move


@pytest.mark.parametrize("channel", ["email", "sms", "push", "organization_email"])
def test_only_open_spaces_are_picked_even_while_a_superadmin_saves(channel):
    row = SimpleNamespace(organization_id=5)
    with servability.request_scope():
        servability._superadmin_admitted.set(True)
        sql = str(notice.affected_spaces(channel, row).query)
    assert "lifecycle_state" in sql and "archived_at" in sql
    assert "suspended" not in sql and "importing" not in sql and "active" in sql


def test_each_space_gets_one_notice_without_the_credential():
    spaces = [SimpleNamespace(pk=1), SimpleNamespace(pk=2), SimpleNamespace(pk=3)]
    queryset = SimpleNamespace(order_by=lambda *_: spaces)
    with patch.object(notice, "affected_spaces", return_value=queryset), \
            patch("apps.tenant_migration.gate_runtime.fanout_tenant_write", side_effect=_boundary), \
            patch.object(notice.transaction, "atomic", nullcontext), \
            patch("config.locale_resolution.override_for", return_value=nullcontext()), \
            patch("apps.core.lock_order.lock_makerspaces", autospec=True) as lock, \
            patch("apps.integrations.notification_links.local_link", return_value="/admin/settings"), \
            patch("apps.notifications.emit.emit_notification") as create:
        notice.tell_spaces("email", PlatformEmailSettings(smtp_host="mail.secret", smtp_password="hunter2"))
    assert [call.args[0] for call in create.call_args_list] == spaces[:2]
    assert {(call.kwargs["event"], call.kwargs["url_path"]) for call in create.call_args_list} == {
        ("platform.sender_changed", "/admin/settings")}
    assert [call.args[0] for call in lock.call_args_list] == [(1,), (2,)]
    text = str([call.kwargs["body"] for call in create.call_args_list])
    assert "hunter2" not in text and "mail.secret" not in text


@pytest.mark.parametrize("enabled,told", [(True, 1), (False, 0)])
def test_a_space_with_the_organization_sender_off_is_not_told(enabled, told):
    spaces = SimpleNamespace(order_by=lambda *_: [SimpleNamespace(pk=1)])
    with patch("apps.makerspaces.platform.feature_enabled", return_value=enabled), \
            patch("apps.tenant_migration.gate_runtime.fanout_tenant_write", side_effect=_boundary), \
            patch.object(notice.transaction, "atomic", nullcontext), \
            patch("config.locale_resolution.override_for", return_value=nullcontext()), \
            patch("apps.core.lock_order.lock_makerspaces", autospec=True), \
            patch("apps.integrations.notification_links.local_link", return_value="/admin/settings"), \
            patch("apps.notifications.emit.emit_notification") as create:
        notice.tell_spaces("organization_email", OrganizationEmailSender(sender_name="Guild"), spaces=spaces)
    assert create.call_count == told


@pytest.mark.parametrize("name,told", [("Guild", 1), ("", 0)])
def test_removing_an_organization_sender_tells_those_who_used_it(name, told):
    from django.db.models.signals import pre_delete

    assert notice._announce_removal in pre_delete._live_receivers(OrganizationEmailSender)[0]
    with patch.object(notice, "affected_spaces") as affected, patch.object(notice, "open_spaces"), \
            patch.object(notice.transaction, "on_commit") as later:
        affected.return_value.values_list.return_value = [1]
        notice._announce_removal(OrganizationEmailSender, OrganizationEmailSender(sender_name=name))
    assert later.call_count == told
