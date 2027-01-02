"""R1-1: every verified personal chat is security-addressable, never a room."""
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts.authority_notices import record
from apps.accounts.models import User
from apps.integrations import security_purpose as policy
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
from apps.integrations.notification_delivery import ensure_deliveries
from apps.integrations.notification_resolution import resolve
from apps.notifications.models_preferences import NotificationPreference
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]
CHATS = ("telegram", "slack", "mattermost", "discord")


@pytest.fixture
def chat_world(request, settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    channel = request.param
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *_: None)
    monkeypatch.setattr("apps.integrations.platform_mail_intents._enqueue", lambda *_: None)
    space = make_space("security-chat-" + channel)
    from apps.integrations.models import CHANNEL_MODULE_KEYS
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications", CHANNEL_MODULE_KEYS[channel]})
    space.save(update_fields=["enabled_modules"])
    user = User.objects.create_user("security-chat-owner", access_status="restricted")
    identity = {"telegram": "123:abc", "slack": "", "mattermost": "https://chat.example.test", "discord": "100:200"}[channel]
    if channel == "slack":
        from apps.integrations.notification_slack import workspace_identity
        identity = workspace_identity("T1")
    config = ChannelConfiguration.objects.create(makerspace=space, channel=channel, provider=channel,
        enabled=True, personal_enabled=True, room_enabled=True, integration_identity=identity)
    config.set_credentials({"bot_token": "123:abc", "team_id": "T1", "server_url": "https://chat.example.test",
        "application_id": "100", "guild_id": "200"})
    config.save(update_fields=["credentials"])
    destination = "a" * 26 if channel == "mattermost" else "1234567"
    endpoint = NotificationEndpoint.objects.create(makerspace=space, user=user, configuration=config,
        channel=channel, provider=channel, destination=destination, provider_subject=destination,
        identity_digest="a" * 64, integration_identity=identity, integration_generation=config.generation,
        verified_at=timezone.now(), consented_at=timezone.now(), consent_version="v1")
    NotificationPreference.objects.create(makerspace=space, user=user, category="api_access", channels=[],
        email_fallback=False, event_overrides={"staff_role_revoked": False})
    receipt = record(None, user, "staff_role_revoked", makerspace=space)
    envelope = NotificationEnvelope.objects.get(source_kind=policy.AUTHORITY_SOURCE, source_id=str(receipt.pk))
    return SimpleNamespace(space=space, user=user, config=config, endpoint=endpoint, envelope=envelope, channel=channel)


@pytest.mark.parametrize("chat_world", CHATS, indirect=True)
def test_chat_only_destination_creates_one_exact_security_delivery(chat_world):
    w = chat_world
    assert list(NotificationEnvelope.objects.filter(source_kind=policy.AUTHORITY_SOURCE)
        .values_list("makerspace_id", "recipient_id", "event")) == [(w.space.pk, w.user.pk, "staff_role_revoked")]
    assert [(t.channel, t.endpoint.pk) for t in resolve(w.envelope)] == [(w.channel, w.endpoint.pk)]
    assert w.envelope.routing_snapshot[w.channel] == {"id": w.endpoint.pk,
        "generation": w.config.generation, "provider": w.channel, "identity": w.config.integration_identity}
    ensure_deliveries(w.envelope)
    assert list(w.envelope.deliveries.values_list("channel", "endpoint_id", "envelope__recipient_id")) == [
        (w.channel, w.endpoint.pk, w.user.pk)]
    assert policy.owner_allowed(w.space, w.user.pk, w.envelope) is True
    assert policy.owner_allowed(w.space, w.user.pk) is False


@pytest.mark.parametrize("chat_world", CHATS, indirect=True)
@pytest.mark.parametrize("change", ["revoked", "rotation", "hold", "module", "forged", "optional"])
def test_chat_security_live_fences_and_optional_optout(chat_world, change):
    w = chat_world
    original_modules = list(w.space.enabled_modules)
    endpoint_before = NotificationEndpoint.objects.filter(pk=w.endpoint.pk).values().get()
    config_before = ChannelConfiguration.objects.filter(pk=w.config.pk).values().get()
    if change == "revoked":
        NotificationEndpoint.objects.filter(pk=w.endpoint.pk).update(revoked_at=timezone.now(), verification_state="revoked")
    elif change == "rotation":
        ChannelConfiguration.objects.filter(pk=w.config.pk).update(generation=w.config.generation + 1)
    elif change == "hold":
        ChannelConfiguration.objects.filter(pk=w.config.pk).update(activation_hold=True)
    elif change == "module":
        w.space.enabled_modules.remove("notifications")
        w.space.save(update_fields=["enabled_modules"])
    elif change == "forged":
        w.envelope.revision = "forged"
        w.envelope.save(update_fields=["revision"])
    else:
        w.envelope.source_kind = "accounts.staff_role"
        w.envelope.event = "staff_role_granted"
        w.envelope.save(update_fields=["source_kind", "event"])
        assert policy.designated(w.envelope) is False
    assert resolve(w.envelope) == []
    if change == "module":
        w.space.enabled_modules = original_modules
        w.space.save(update_fields=["enabled_modules"])
        # Pin every input to the failed restoration; do not mask a live refusal.
        from apps.makerspaces.platform import module_enabled
        from apps.integrations.dispatch_channels import channel_module_blocks
        from apps.integrations.notification_resolution import endpoint_eligible
        w.space.refresh_from_db()
        assert w.space.enabled_modules == original_modules
        # D1/V12 (migration 0045): removing `notifications` rotates a chat configuration and revokes its
        # endpoints in the database. The rows are kept, but re-enabling the module never revives them:
        # the person reconnects, and a security notice never reaches a destination that was revoked.
        endpoint_after = NotificationEndpoint.objects.filter(pk=w.endpoint.pk).values().get()
        reconnect = {"verification_state", "revoked_at"}
        assert {k: v for k, v in endpoint_after.items() if k not in reconnect} == {
            k: v for k, v in endpoint_before.items() if k not in reconnect}
        assert endpoint_after["verification_state"] == "revoked" and endpoint_after["revoked_at"] is not None
        config_after = ChannelConfiguration.objects.filter(pk=w.config.pk).values().get()
        assert config_after["generation"] == config_before["generation"] + 1
        assert {k: v for k, v in config_after.items() if k != "generation"} == {
            k: v for k, v in config_before.items() if k != "generation"}
        assert policy.eligible(w.envelope) is True
        assert module_enabled(w.envelope.makerspace, "notifications") is True
        assert channel_module_blocks(w.envelope.makerspace, w.channel) is False
        assert endpoint_eligible(w.endpoint, w.envelope) is False
        assert resolve(w.envelope) == []


@pytest.mark.parametrize("chat_world", CHATS, indirect=True)
def test_real_provider_owner_boundary_accepts_security_receipt_and_rechecks_withdrawal(chat_world, monkeypatch):
    from apps.integrations.notification_providers import ProviderResult, provider_for
    w = chat_world
    ensure_deliveries(w.envelope)
    delivery = w.envelope.deliveries.get()
    posts = []
    if w.channel == "telegram":
        def send_text(token, destination, text):
            posts.append((destination, text))
            return ProviderResult(True, "77")
        monkeypatch.setattr("apps.integrations.notification_telegram.send_text", send_text)
    elif w.channel == "slack":
        def slack(method, **kwargs):
            if method == "auth.test":
                return {"team_id": "T1"}
            if method == "conversations.open":
                return {"channel": {"id": "D1"}}
            posts.append(kwargs["data"])
            return {"ok": True, "ts": "77"}
        monkeypatch.setattr("apps.integrations.notification_slack.slack_api", slack)
    elif w.channel == "mattermost":
        def mattermost(base, method, path, **kwargs):
            if path == "/api/v4/users/me":
                return {"id": "b" * 26, "is_bot": True}
            if path.startswith("/api/v4/users/"):
                return {"id": w.endpoint.destination}
            if path == "/api/v4/channels/direct":
                return {"id": "private-channel"}
            posts.append(kwargs["data"])
            return {"id": "77"}
        monkeypatch.setattr("apps.integrations.notification_mattermost.mattermost_api", mattermost)
    else:
        def discord(method, url, **kwargs):
            if url.endswith("/users/@me/channels"):
                return {"id": "1234"}
            posts.append(kwargs["data"])
            return {"id": "77"}
        monkeypatch.setattr("apps.integrations.notification_discord.api", discord)
    provider = provider_for(w.config)
    result = provider.send(delivery, policy.render(w.envelope))
    assert (result.accepted, result.provider_id, result.error_code) == (True, "77", "")
    assert len(posts) == 1
    if w.channel == "telegram":
        assert posts == [(w.endpoint.destination, policy.SUBJECT + "\n" + policy.BODY)]
    elif w.channel == "slack":
        assert (posts[0]["channel"], posts[0]["text"]) == ("D1", policy.SUBJECT + "\n" + policy.BODY)
    elif w.channel == "mattermost":
        assert (posts[0]["channel_id"], posts[0]["message"]) == ("private-channel", policy.SUBJECT + "\n" + policy.BODY)
    else:
        assert posts == [{"content": policy.SUBJECT + "\n" + policy.BODY,
            "allowed_mentions": {"parse": []}, "nonce": str(delivery.pk), "enforce_nonce": True}]
    NotificationEndpoint.objects.filter(pk=w.endpoint.pk).update(revoked_at=timezone.now())
    result = provider.send(delivery, policy.render(w.envelope))
    assert (result.accepted, result.error_code, len(posts)) == (False, "invalid_endpoint", 1)


@pytest.mark.parametrize("chat_world", CHATS, indirect=True)
def test_real_optional_staff_gain_retains_chat_and_event_optouts(chat_world):
    from apps.accounts.staff_role_notices import _emit, eligible
    from apps.makerspaces.models import MakerspaceMembership
    from apps.integrations.models import NotificationPreference as TenantPreference
    w = chat_world
    User.objects.filter(pk=w.user.pk).update(access_status="active")
    w.user.refresh_from_db()
    row = MakerspaceMembership.staff_tracks.create(user=w.user, makerspace=w.space, track="staff", status="active",
        role="inventory_manager", assigned_role=w.space.roles.get(slug="inventory_manager"))
    _emit(row)
    envelope = NotificationEnvelope.objects.get(source_kind="accounts.staff_role", source_id=str(row.pk),
        recipient=w.user, event="staff_role_granted")
    assert eligible(envelope) is True
    assert policy.designated(envelope) is False
    TenantPreference.objects.update_or_create(makerspace=w.space, feature="api_access", channel=w.channel,
        defaults={"enabled": True})
    preference = NotificationPreference.objects.get(makerspace=w.space, user=w.user, category="api_access")
    assert resolve(envelope) == []  # the real source is valid; the saved channel opt-out wins
    preference.channels = [w.channel]
    preference.event_overrides = {"staff_role_granted": False}
    preference.save(update_fields=["channels", "event_overrides"])
    assert resolve(envelope) == []
    preference.event_overrides = {"staff_role_granted": True}
    preference.save(update_fields=["event_overrides"])
    assert [(target.channel, target.endpoint.pk) for target in resolve(envelope)] == [(w.channel, w.endpoint.pk)]
