"""Local provider responses for the D07 batch 20 integration commands."""
from contextlib import contextmanager
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import patch

from tests.census.adapters.d07_factory import public_dns


TELEGRAM = ("telegram-test-alert", "POST")
TWILIO = ("whatsapp-twilio-template-refresh", "POST")
DISCORD = ("notification-discord-install", "POST")
MATTERMOST = ("notification-mattermost-install", "POST")
CASES = {TELEGRAM, TWILIO, DISCORD, MATTERMOST}
ACCOUNT = "AC" + "a" * 32
CONTENT = "HX" + "b" * 32
MESSAGE = "D07 test alert"
CHAT_ID = "-100200300"
DISCORD_KEY = "c" * 64
MATTERMOST_ORIGIN = "https://d07-mattermost.example.com"


def control(case, world, settings):
    from cryptography.fernet import Fernet
    from django.utils import timezone
    from apps.integrations.models_cutover import NotificationCutover
    from apps.integrations.models_endpoints import ChannelConfiguration, WhatsAppTemplate

    space = world.space
    scope = {"makerspace_id": space.pk}
    if not settings.API_CLIENT_ENC_KEY:
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    if case == TELEGRAM:
        # 1290 sweep: provide the body-scoped tenant and an activated local bot configuration; backend/apps/integrations/views.py:96-123 and backend/apps/makerspaces/origin_scope_routes.py:133-137
        row, _ = ChannelConfiguration.objects.update_or_create(makerspace=space, channel="telegram",
                                                               defaults={"provider": "telegram", "enabled": True,
                                                                         "room_enabled": True})
        row.set_credentials({"bot_token": "d07-telegram-token"})
        row.save(update_fields=["credentials", "updated_at"])
        space.telegram_group_chat_id = CHAT_ID
        space.save(update_fields=["telegram_group_chat_id"])
        NotificationCutover.objects.update_or_create(pk=1, defaults={"route": "canonical",
            "sending_enabled": True, "activated_at": timezone.now()})
        return {}, {**scope, "message": MESSAGE}, None, None
    if case == TWILIO:
        # 1290 sweep: template refresh runs in the canonical cutover phase; backend/apps/integrations/notification_cutover.py:58-67 and notification_wa_twilio_templates.py:91-93
        NotificationCutover.objects.update_or_create(pk=1, defaults={"route": "canonical"})
        # 1290 sweep: refresh an actual binding with valid encrypted Twilio credentials; backend/apps/integrations/notification_wa_twilio_views.py:131-142 and notification_wa_twilio_templates.py:91-146
        row, _ = ChannelConfiguration.objects.update_or_create(makerspace=space, channel="whatsapp",
                                                               defaults={"provider": "twilio"})
        row.set_credentials({"account_sid": ACCOUNT, "auth_token": "d" * 32,
                             "whatsapp_sender": "+15005550006", "public_base_url": "https://d07.example.com"})
        row.save(update_fields=["credentials", "updated_at"])
        WhatsAppTemplate.objects.create(configuration=row, event="request.accepted", audience="member",
                                        locale="en", template_name=CONTENT, needs_review=True)
        return scope, {"content_sids": [CONTENT]}, None, None
    # 1290 sweep: configure the channel record and send a complete install command through the real generation writer; backend/apps/integrations/notification_slack_views.py:197-218 and notification_slack_oauth.py:108-125
    channel = "discord" if case == DISCORD else "mattermost"
    row, _ = ChannelConfiguration.objects.update_or_create(makerspace=space, channel=channel,
                                                           defaults={"provider": channel})
    body = {"bot_token": "d07-bot-token", "client_secret": "d07-client-secret"}
    if case == DISCORD:
        body.update(application_id="123", public_key=DISCORD_KEY, guild_id="456")
    else:
        body.update(server_url=MATTERMOST_ORIGIN, client_id="m" * 26, webhook_token="d07-webhook-token")
    return scope, body, None, (channel, row.generation + 1)


@contextmanager
def io(case):
    if case == TELEGRAM:
        # 1290 sweep: intercept only the Telegram HTTP call and verify its room and message; backend/apps/integrations/telegram.py:56-88
        @contextmanager
        def reply(request, *, timeout):
            assert timeout == 5 and request.full_url.endswith("/botd07-telegram-token/sendMessage")
            assert json.loads(request.data) == {"chat_id": CHAT_ID, "text": MESSAGE}
            yield SimpleNamespace(status=200, read=BytesIO(b'{"ok":true,"result":{"message_id":1}}').read)

        with patch("apps.integrations.telegram.urllib_request.urlopen", side_effect=reply):
            yield None
        return
    if case == TWILIO:
        # 1290 sweep: serve the provider's approval and approved text so binding verification remains live; backend/apps/integrations/notification_wa_twilio_templates.py:75-88,107-126
        from apps.integrations.notification_wa_twilio_http import CONTENT_ROOT

        def reply(credentials, url):
            assert credentials.account_sid == ACCOUNT
            payload = {"account_sid": ACCOUNT, "sid": CONTENT}
            if url == f"{CONTENT_ROOT}/{CONTENT}/ApprovalRequests":
                return {**payload, "whatsapp": {"status": "approved"}}, None
            assert url == f"{CONTENT_ROOT}/{CONTENT}"
            return {**payload, "language": "en", "types": {"twilio/text": {"body": "Your request was accepted."}}}, None

        with patch("apps.integrations.notification_wa_twilio_templates.call", side_effect=reply):
            yield None
        return

    # 1290 sweep: resolve only the fixture host and fake its HTTPS connection while retaining address and provider identity checks; backend/apps/integrations/notification_mattermost_http.py:30-53 and notification_slack_http.py:39-92
    host = "discord.com" if case == DISCORD else "d07-mattermost.example.com"
    replies = ({"/api/v10/applications/@me": {"id": "123", "verify_key": DISCORD_KEY},
                "/api/v10/guilds/456": {"id": "456"}} if case == DISCORD else
               {"/api/v4/users/me": {"id": "d07-bot", "is_bot": True}})

    def dns(name, port, *args, **kwargs):
        assert (name, port) == (host, 443)
        return public_dns(name, port, *args, **kwargs)

    class Connection:
        def __init__(self, target, address):
            assert target.hostname == host and address.sockaddr == ("93.184.216.34", 443)
            self.payload = None

        def request(self, method, path, *, body, headers):
            assert method == "GET" and body is None
            assert headers["Authorization"] == ("Bot" if case == DISCORD else "Bearer") + " d07-bot-token"
            self.payload = json.dumps(replies[path]).encode()

        def getresponse(self):
            return SimpleNamespace(status=200, read=BytesIO(self.payload).read)

        def close(self):
            pass

    with patch("socket.getaddrinfo", side_effect=dns), \
            patch("apps.integrations.notification_slack_http._PinnedHTTPSConnection", Connection):
        yield None


def assert_control(case, response, witness):
    # 1290 sweep: require delivered Telegram, an approved Twilio binding or the exact new installation generation; backend/apps/integrations/views.py:123-138 and notification_slack_views.py:212-218
    if case == TELEGRAM:
        assert response.data["delivered"] is True
    elif case == TWILIO:
        assert response.data == {"checked": 1, "approved": 1, "unavailable": 0}
    else:
        channel, generation = witness
        assert response.data == {"channel": channel, "generation": generation, "configured": True}
