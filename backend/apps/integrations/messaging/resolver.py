"""Resolve canonical tenant senders and installation-wide platform senders."""
import logging
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.conf import settings

from apps.integrations.models import PlatformSmsSettings, PlatformWhatsAppSettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedSender:
    channel: str
    sender_key: str
    provider: str
    provider_source: str
    makerspace_id: int | None = None
    account_sid: str = ""
    from_number: str = ""
    phone_number_id: str = ""
    business_account_id: str = ""
    auth_token: str = field(default="", repr=False)
    access_token: str = field(default="", repr=False)
    app_secret: str = field(default="", repr=False)
    verify_token: str = field(default="", repr=False)


def sender_key(channel, *, account_sid="", from_number="", business_account_id="", phone_number_id=""):
    if channel == "sms":
        return f"twilio:{account_sid}:{from_number}" if account_sid and from_number else None
    if channel == "whatsapp":
        return f"meta:{business_account_id}:{phone_number_id}" if business_account_id and phone_number_id else None
    raise ValueError("Unsupported addressed channel.")


def webhook_base():
    value = settings.MESSAGING_WEBHOOK_BASE_URL.rstrip("/")
    try:
        parsed = urlsplit(value)
        parsed.port  # Validate a configured port as well as the host.
        return value if (parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username
                         and not parsed.password and not parsed.query and not parsed.fragment
                         and not any(ord(char) < 32 or ord(char) == 127 for char in value)) else ""
    except ValueError:
        return ""


def resolve_sender(makerspace, channel):
    if channel not in ("sms", "whatsapp"):
        raise ValueError("Unsupported addressed channel.")
    if makerspace is not None:
        from apps.integrations.notification_sender import canonical_sender
        try:
            return canonical_sender(makerspace, channel)
        except Exception:
            logger.warning("canonical_sender_unreadable", extra={"channel": channel, "makerspace_id": makerspace.pk})
            return None
    if not webhook_base():
        return None
    try:
        if channel == "sms":
            row = PlatformSmsSettings.objects.filter(pk=1, notifications_enabled=True).first()
            if row is None or row.notifications_from_number == row.from_number:
                return None
            key = sender_key(channel, account_sid=row.account_sid, from_number=row.notifications_from_number)
            token = row.get_auth_token()
            if key and token:
                return ResolvedSender(channel, key, "twilio", "platform", account_sid=row.account_sid,
                                      from_number=row.notifications_from_number, auth_token=token)
            return None
        row = PlatformWhatsAppSettings.objects.filter(pk=1, is_enabled=True).first()
        if row is None:
            return None
        key = sender_key(channel, business_account_id=row.business_account_id, phone_number_id=row.phone_number_id)
        token, secret = row.get_secret("access_token"), row.get_secret("app_secret")
        verify = row.webhook_verify_token
        if key and token and secret and verify:
            return ResolvedSender(channel, key, "meta", "platform", phone_number_id=row.phone_number_id,
                                  business_account_id=row.business_account_id, access_token=token,
                                  app_secret=secret, verify_token=verify)
    except Exception:
        logger.warning("messaging_sender_unreadable", extra={"channel": channel})
    return None


def webhook_urls(channel, makerspace_id=None):
    owner = f"m/{makerspace_id}" if makerspace_id is not None else "platform"
    configured = webhook_base()
    if not configured:
        return {kind: "" for kind in (("status", "inbound") if channel == "sms" else ("callback",))}
    base = configured + "/api/v1/integrations/messaging/"
    if channel == "sms":
        return {kind: f"{base}twilio/{owner}/{kind}#rc=5&rp=5xx,ct,rt" for kind in ("status", "inbound")}
    return {"callback": f"{base}whatsapp/{owner}"}
