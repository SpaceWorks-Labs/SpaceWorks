"""Where names leave the app: pointing a room, mail server or partner credential asks for the window.

backend-B09-r5b. Who receives a message is a disclosure like opening a name page, so a superadmin with no
open personal-data window may not set it up, change it or test it. Everyone else always passes.
"""

from apps.accounts import pii_presentation
from apps.apiclients.scope_registry_booking_reads import BOOKING_READ
from apps.apiclients.scope_registry_reads import PARTICIPANT_READ
from apps.integrations.notification_enums import ChatNotificationChannel

#: API client scopes whose answers carry a person's name (participants and bookings `display_name`).
NAMED_SCOPES = frozenset({PARTICIPANT_READ, BOOKING_READ})

#: Space settings that decide where messages with names are delivered.
DELIVERY_FIELDS = ("telegram_group_chat_id", "smtp_host", "smtp_port", "smtp_username", "email_provider")
DELIVERY_SECRETS = ("telegram_bot_token", "slack_webhook_url", "mattermost_webhook_url", "discord_webhook_url",
                    "smtp_password", "email_provider_config")


def require_window(user, makerspace_id):
    pii_presentation.require_pii_access(user, makerspace_id)


def destination_carries_names(channel, payload_version):
    """A version 2 signed webhook is sent identifiers and times only (`webhook_schema.structured_body`)."""
    return not (channel == ChatNotificationChannel.WEBHOOK and payload_version == 2)


def settings_redirect_names(space, values):
    """A save points delivery somewhere new. Clearing a field or resending the stored value does not."""
    if any(values.get(field) for field in DELIVERY_SECRETS):
        return True
    return any(values.get(field) and values[field] != getattr(space, field, None) for field in DELIVERY_FIELDS)


def require_for_scopes(user, makerspace_id, scopes):
    if makerspace_id is not None and NAMED_SCOPES.intersection(scopes or ()):
        require_window(user, makerspace_id)


def require_for_change(user, client, values):
    """An API client edit, judged on what it will be afterwards. Revoking is always open."""
    if values.get("is_active", client.is_active):
        require_for_scopes(user, client.makerspace_id, values.get("scopes", client.scopes))
