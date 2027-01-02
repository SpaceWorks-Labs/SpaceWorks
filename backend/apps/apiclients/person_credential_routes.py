"""The one place a personal or OAuth token is kept from minting or changing a credential.

A token must never leave behind something that still works after the token is revoked, or
replace a live secret (decision 2206). Two rules, applied by `person_scopes.admit` to every
request a token makes:

* by route name, for routes that exist to issue or manage a secret, PIN or bearer link;
* by body field, for ordinary settings routes that also accept a secret, so those stay
  usable for everything else.

`tests/apiclients/test_token_credential_routes_b23.py` reads the whole API schema and fails
when a new staff route is credential-shaped and neither rule covers it.
"""
from apps.accounts.constants import STAFF_API_PATH_PREFIXES

# Any method, any route (session-only acts even for a Space Manager whose token holds staff:write).
NAME_PARTS = ("api-client", "api-key", "api-settings", "access-token", "oauth", "security-settings",
              "pii-access", "mfa", "passkey", "reauth", "staff-invitation", "staff-role",
              "backup", "tenant-migration", "payment-settings", "integration-credential",
              "account-session",
              "contract-channel")  # its answers carry signed callback addresses
# Staff routes, any method: the response or the request is itself a credential.
STAFF_NAME_PARTS = ("credential", "rotate", "adapter-webhook", "reset-password", "staff-invite",
                    "claim-code", "invite-link", "analytics-login",
                    "messaging-settings",
                    # The offline roster and the badge desk's rows copy every attendee's pass token.
                    "check-in-offline", "badge-desk")
# Staff routes, writes only: reading them shows no secret, writing them makes or replaces one.
STAFF_WRITE_NAME_PARTS = ("notification-destination", "device-enrollment", "device-list", "kiosk-station",
                          "check-in-station", "maintenance-feed", "presence-display", "opt-in-link",
                          "speaker-invite", "organization-invitation", "hosting-invitation",
                          "analytics-connection", "grafana", "payment-connect", "image-adapter", "telemetry")
# The person's own bearer links, on member and public paths (decision 2224): a token never creates or
# replaces one, so revoking the app ends everything it could reach. Reading their state stays open.
WRITE_NAMES = frozenset({
    "member-card-rotate-link", "member-booking-rotate-checkin", "member-booking-feed-settings",
    "member-event-calendar-feed", "member-personal-calendar-feed",
    # A team join link, and a kiosk operator lease.
    "events-programme-member-teams-invite", "kiosk-station-operator-lease",
})
# Secrets that a general settings route accepts beside ordinary fields.
SECRET_BODY_FIELDS = frozenset({
    "password", "secret", "signing_secret", "embed_secret", "api_key", "apple_p12_password",
    "smtp_password", "telegram_bot_token", "slack_webhook_url", "discord_webhook_url",
    "mattermost_webhook_url", "webhook_url", "sms_auth_token", "whatsapp_access_token",
    "whatsapp_app_secret", "whatsapp_webhook_verify_token",
    "bot_token", "client_secret", "webhook_token", "bounce_secret",
})


def named(path, name, *, write):
    """Whether the route's name alone closes it to tokens."""
    lowered = (name or "").lower()
    if write and lowered in WRITE_NAMES:
        return True
    parts = NAME_PARTS
    if path.startswith(STAFF_API_PATH_PREFIXES):
        parts += STAFF_NAME_PARTS + (STAFF_WRITE_NAME_PARTS if write else ())
    return any(part in lowered for part in parts)


def _holds_secret(value):
    if isinstance(value, dict):
        return any(key in SECRET_BODY_FIELDS or _holds_secret(item) for key, item in value.items())
    return isinstance(value, list) and any(_holds_secret(item) for item in value)


def sends_secret(request):
    """Whether this write names a secret field, in any body the route accepts.

    DRF parses once and keeps the result for the view; an unreadable body is its usual 400."""
    return _holds_secret(request.data)
