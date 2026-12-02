"""Lane C inventory shard, part 8 (C2): signed provider callbacks addressed by `makerspace_id` (Slack, Mattermost, Discord, WhatsApp Meta).

Importing never touches the database. These are anonymous, signed, non-account protocols: the signature is the authority and a
tenant's secrets are its own. Every secret is a throw-away test value derived from the space id (the same shape
`tests/p2_chat/test_signatures.py` and `tests/p2_wa_meta/conftest.py` sign with); the Discord key pair is generated in the test.
`WEBHOOKS` maps (route name, verb) -> `Hook`: seed a space's configuration, then sign ONE request for it. The probe
(`test_inv_lane_c_05_D07`) re-addresses the HOME-signed request to the foreign and to a missing `makerspace_id`.
"""
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Callable

SELECTOR = "makerspace_id"
MISSING_ID = 987654321  # `inventory_census_D07.MISSING` (kept literal: this shard must import without the harness)
_CHAT = "apps/integrations/notification_slack_views.py"
# (foreign answer, missing answer, "file:line"). Decision 1119(c): the chat callbacks answer ONE refusal for a configured foreign space, a
# missing space and a wrong signature (the Meta shape), so no makerspace id is told apart by an anonymous caller.
CHAT_PAIR = ((403, "invalid_signature"), (403, "invalid_signature"), _CHAT + ":refused() for the missing space, the unconfigured channel and the bad signature")
META_PAIR = ((403, "invalid_webhook"), (403, "invalid_webhook"), "apps/integrations/notification_wa_meta_views.py:92 / :77")


@dataclass(frozen=True)
class Hook:
    seed: Callable  # (space) -> ctx
    url: Callable  # (ctx, makerspace_id) -> kwargs of `reverse`
    signed: Callable  # (ctx) -> dict(path-less request pieces): `data` bytes, `headers`, `query`
    status: int
    pair: tuple
    selector: str = SELECTOR  # the path slot the probe re-addresses (a `makerspace_id`, or a space's `public_code`)
    ref: Callable = None  # (space) -> the slot value naming that space; default: its primary key

    @property
    def missing(self):
        return "d07-missing-code" if self.ref else MISSING_ID

    def value(self, space):
        return self.ref(space) if self.ref else space.pk


def _secret(space):
    return f"d07-lane-c8-{space.pk}"


def _config(space, channel, provider, creds, identity):
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(space.pk):
        row, _created = ChannelConfiguration.objects.get_or_create(makerspace=space, channel=channel, defaults={
            "provider": provider, "enabled": True, "room_enabled": channel != "whatsapp", "personal_enabled": True,
            "integration_identity": identity})
        row.set_credentials(creds)
        row.save(update_fields=["credentials"])
    return row


def _ed25519(space):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(_secret(space).encode()).digest())


def seed_chat(channel):
    def seed(space):
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        secret = _secret(space)
        public = _ed25519(space).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        _config(space, channel, channel, {"bot_token": "private-bot-token", "client_id": "app-id", "client_secret": secret,
                "signing_secret": secret, "server_url": "https://chat.example", "application_id": "123", "guild_id": "456",
                "public_key": public, "webhook_token": secret, "team_id": "T123"},
                {"slack": "T123", "mattermost": "https://chat.example", "discord": "123:456"}[channel])
        return {"space": space, "channel": channel}
    return seed


def sign_chat(ctx):
    space, channel = ctx["space"], ctx["channel"]
    stamp = str(int(time.time()))
    if channel == "slack":
        body = json.dumps({"type": "url_verification", "challenge": "d07"}, separators=(",", ":")).encode()
        digest = hmac.new(_secret(space).encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256).hexdigest()
        return {"data": body, "headers": {"HTTP_X_SLACK_REQUEST_TIMESTAMP": stamp, "HTTP_X_SLACK_SIGNATURE": "v0=" + digest}}
    if channel == "discord":
        body = json.dumps({"type": 1}, separators=(",", ":")).encode()
        signature = _ed25519(space).sign(stamp.encode() + body).hex()
        return {"data": body, "headers": {"HTTP_X_SIGNATURE_TIMESTAMP": stamp, "HTTP_X_SIGNATURE_ED25519": signature}}
    body = json.dumps({"token": _secret(space), "text": "untrusted", "user_id": "untrusted"}, separators=(",", ":")).encode()
    return {"data": body, "headers": {}}


def seed_meta(space):
    secret = _secret(space)
    row = _config(space, "whatsapp", "meta", {"app_id": "100", "app_secret": secret, "business_account_id": "200", "phone_number_id": "300",
                                              "access_token": "test-permanent-token", "webhook_verify_token": "verify-" + secret}, "meta-install-1")
    return {"space": space, "config": row, "secret": secret}


def meta_url(ctx, makerspace_id):
    return {"makerspace_id": makerspace_id, "generation": ctx["config"].generation, "phone_number_id": "300"}


def sign_meta_post(ctx):
    payload = {"object": "whatsapp_business_account", "entry": [{"id": "200", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "300"},
        "messages": [{"id": "wamid.d07c8", "from": "15551234567", "timestamp": str(int(time.time())), "type": "text", "text": {"body": "Hello"}}]}}]}]}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = "sha256=" + hmac.new(ctx["secret"].encode(), raw, hashlib.sha256).hexdigest()
    return {"data": raw, "headers": {"HTTP_X_HUB_SIGNATURE_256": signature}}


def sign_meta_get(ctx):
    return {"query": {"hub.mode": "subscribe", "hub.verify_token": "verify-" + ctx["secret"], "hub.challenge": "d07challenge"}}


def chat_url(ctx, makerspace_id):
    return {"makerspace_id": makerspace_id}


def seed_bounce(space):
    """The space's inbound bounce secret, sealed by `NotificationTimingPolicy.set_bounce_secret`."""
    from apps.integrations.models_timing import NotificationTimingPolicy
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(space.pk):
        policy = NotificationTimingPolicy.objects.filter(makerspace=space).first() or NotificationTimingPolicy(makerspace=space)
        policy.set_bounce_secret(_secret(space))
        policy.save()
    return {"space": space}


def sign_bounce(ctx):
    stamp = str(int(time.time()))
    raw = json.dumps({"event_id": "d07c8-evt", "address": "member@example.test", "reason": "bounce"}, separators=(",", ":")).encode()
    digest = hmac.new(_secret(ctx["space"]).encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return {"data": raw, "headers": {"HTTP_X_SPACEWORKS_TIMESTAMP": stamp, "HTTP_X_SPACEWORKS_SIGNATURE": digest}}


BOUNCE_PAIR = ((403, "permission_denied"), (403, "permission_denied"),
               "apps/integrations/views_bounce.py: _signed_callback_space() refuses a missing space like a bad signature (decision 1119(c))")

WEBHOOKS = {
    ("email-bounce-webhook", "POST"): Hook(seed_bounce, chat_url, sign_bounce, 200, BOUNCE_PAIR),
    ("notification-slack-inbound", "POST"): Hook(seed_chat("slack"), chat_url, sign_chat, 200, CHAT_PAIR),
    ("notification-discord-inbound", "POST"): Hook(seed_chat("discord"), chat_url, sign_chat, 200, CHAT_PAIR),
    ("notification-mattermost-inbound", "POST"): Hook(seed_chat("mattermost"), chat_url, sign_chat, 200, CHAT_PAIR),
    ("whatsapp-meta-webhook", "POST"): Hook(seed_meta, meta_url, sign_meta_post, 200, META_PAIR),
    ("whatsapp-meta-webhook", "GET"): Hook(seed_meta, meta_url, sign_meta_get, 200, META_PAIR),
}
from tests.census.inv_lane_c_10_D07 import hooks as _extra_hooks  # noqa: E402  (provider callbacks of part 10; no database at import)
WEBHOOKS.update(_extra_hooks(Hook, _config, _secret))
WEBHOOK_ROUTES = frozenset(name for name, _verb in WEBHOOKS)


def environment(operation, settings):
    """A throw-away deployment key for the sealed provider credentials."""
    if operation.bare_name in WEBHOOK_ROUTES:
        from cryptography.fernet import Fernet
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
        settings.MESSAGING_WEBHOOK_BASE_URL = "https://callbacks.example.test"  # the public URL a Twilio SMS signature covers
        settings.WHATSAPP_GRAPH_VERSION = "v23.0"


def send(op, hook, context, makerspace_id, overrides=None):
    """The HOME-signed request addressed to `makerspace_id` (and any other path value in `overrides`), from an anonymous client."""
    from django.core.cache import cache
    from django.urls import reverse
    from rest_framework.test import APIClient
    request = hook.signed(context)
    cache.clear()
    url = reverse(op.name, kwargs={**hook.url(context, makerspace_id), **(overrides or {})})
    client = APIClient()
    if "query" in request:
        return client.get(url, request["query"])
    return getattr(client, op.method.lower())(url, request["data"], content_type=request.get("content_type", "application/json"),
                                              **request["headers"])
