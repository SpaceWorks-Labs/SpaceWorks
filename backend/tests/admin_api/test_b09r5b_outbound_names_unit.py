"""backend-B09-r5b: pointing a chat room, mail server or partner credential at names asks for the window."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import pii_presentation
from apps.integrations import outbound_names as names


@pytest.fixture
def shut():
    with patch.object(pii_presentation, "pii_visible", return_value=False):
        yield


def _refused(call):
    with pytest.raises(PermissionDenied) as caught:
        call()
    assert caught.value.detail["code"] == "pii_access_required"


@pytest.mark.parametrize("channel,version,carries", [
    ("slack", 1, True), ("slack", 2, True), ("discord", 1, True), ("mattermost", 1, True), ("telegram", 1, True),
    ("webhook", 1, True), ("webhook", 2, False),
])
def test_only_a_version_2_webhook_is_free_of_names(channel, version, carries):
    assert names.destination_carries_names(channel, version) is carries


SPACE = SimpleNamespace(telegram_group_chat_id="-1", smtp_host="mail.old", smtp_port=587, smtp_username="",
                        email_provider="smtp")


@pytest.mark.parametrize("values,asks", [
    ({"telegram_group_chat_id": "-2"}, True), ({"telegram_bot_token": "t"}, True),
    ({"slack_webhook_url": "https://x"}, True), ({"mattermost_webhook_url": "https://x"}, True),
    ({"discord_webhook_url": "https://x"}, True), ({"smtp_host": "mail.new"}, True), ({"smtp_password": "p"}, True),
    ({"email_provider_config": {"api_key": "k"}}, True),
    ({"telegram_group_chat_id": "-1", "smtp_host": "mail.old", "smtp_port": 587}, False),
    ({"smtp_host": "", "slack_webhook_url": ""}, False), ({"public_display_name": "Lab"}, False),
])
def test_a_settings_save_asks_only_when_it_points_delivery_somewhere(values, asks):
    assert names.settings_redirect_names(SPACE, values) is asks


@pytest.mark.parametrize("scopes,asks", [
    (["participants:read", "events:read"], True), (["bookings:read"], True),
    (["events:read", "orders:read"], False), (["legacy:v1"], False),
])
def test_an_api_client_asks_when_a_scope_answers_with_names(shut, scopes, asks):
    if asks:
        _refused(lambda: names.require_for_scopes(object(), 4, scopes))
    else:
        names.require_for_scopes(object(), 4, scopes)


def test_revoking_a_named_api_client_is_always_open(shut):
    client = SimpleNamespace(is_active=True, makerspace_id=4, scopes=["bookings:read"])
    names.require_for_change(object(), client, {"is_active": False})
    _refused(lambda: names.require_for_change(object(), client, {"label": "x"}))


def _request(**data):
    return SimpleNamespace(user=SimpleNamespace(access_status="active"), data=data)


def test_chat_installations_are_refused(shut):
    from apps.integrations import notification_slack_views as views

    with patch.object(views, "channel_write_space", return_value=SimpleNamespace(pk=4)), \
            patch.object(views, "require_recent_reauth"), patch.object(views, "configuration") as configuration:
        # The switches answer first (a channel that is off says so); nothing is read or installed without the window.
        with patch.object(views, "install_mattermost") as mattermost, patch.object(views, "install_discord") as discord, \
                patch.object(views.ChatInstallationView, "serializer_class") as serializer:
            _refused(lambda: views.ChatInstallationView().post(_request(), 4))
            _refused(lambda: views.SlackInstallStartView().post(_request(), 4))
    for untouched in (mattermost, discord, serializer, configuration.return_value.get_credentials):
        untouched.assert_not_called()


def test_channel_settings_are_refused_but_switching_off_is_not(shut):
    from apps.integrations import notification_api_channels as views

    for data, refused in (({"enabled": True}, True), ({"enabled": False}, False)):
        serializer = SimpleNamespace(is_valid=lambda **_: True, validated_data=data)
        with patch.object(views, "channel_write_space", return_value=SimpleNamespace(pk=4)), \
                patch.object(views, "ChannelPatchSerializer", return_value=serializer), \
                patch.object(views, "ChannelSerializer"), \
                patch("apps.integrations.notification_configuration.rotates_sender", return_value=False), \
                patch("apps.integrations.notification_configuration.configure") as configure:
            call = lambda: views.ChannelSettingsView().patch(_request(**data), 4, "slack")
            _refused(call) if refused else call()
        assert configure.called is not refused


def test_messaging_sender_settings_and_test_are_refused(shut):
    from apps.integrations.messaging import views_settings, views_test

    space = SimpleNamespace(pk=4)
    with patch.object(views_settings, "settings_space", return_value=space), \
            patch.object(views_settings, "require_space_wide"), patch.object(views_settings, "require_recent_reauth"), \
            patch.object(views_settings, "save_settings") as save:
        _refused(lambda: views_settings.MessagingSettingsView().patch(_request(), 4))
    save.assert_not_called()
    serializer = SimpleNamespace(is_valid=lambda **_: True, validated_data={})
    with patch.object(views_test, "settings_space", return_value=space), \
            patch.object(views_test, "MessagingTestSerializer", return_value=serializer):
        _refused(lambda: views_test.MessagingTestView().post(_request(), 4))
