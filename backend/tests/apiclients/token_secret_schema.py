"""Walk an API schema for routes that let a token take or receive a secret (backend-B23 F1, r2 F5).

Every route a token could reach is read: staff, member and public. A secret-shaped field is accepted
only when the route is closed to tokens, when the body rule refuses it (requests), when the
serializer declares it write-only (responses), or when `EXEMPT` names that route, direction and field.
"""
import re

from django.urls import get_resolver

from apps.accounts.surface_policy import PLATFORM_ROUTES
from apps.apiclients import person_credential_routes as routes

SECRET_SHAPED = re.compile(r"secret|password|api_key|private_key|(^|_)pin$|(^|_)token$"
                           r"|webhook_url$|claim_url|invite_url|feed_url|check_url")
# Closed to every token by path (`person_scopes._credential_route`).
CLOSED_PREFIXES = ("/api/v1/auth/", "/control/", "/api/v1/admin/platform/")
# Field names that are never a secret, on any route.
NOT_A_SECRET = {
    "public_token": "a record's public id: acting on it needs its owner's session; the open status page shows no PII",
    "colour_token": "the name of a design colour",
    "publication_token": "the number of a published page revision",
    "has_password": "a yes/no flag", "password_login": "a yes/no flag", "smtp_password_set": "a yes/no flag",
    "embed_secret_set": "a yes/no flag", "signing_secret_set": "a yes/no flag",
    "signing_secret_grace_until": "a date",
    "domain_verification_token": "published in the space's DNS",
    "public_api_key": "the publishable key public pages send",
}
# reason -> "route direction field" entries, comma separated.
_BY_REASON = {
    "the caller presents a link or code they already hold; nothing new is made": """
        member-issues sent booking_token, public-issue-report sent booking_token,
        contextual-request-self sent booking_token, pricing-quote sent event_token, pricing-quote sent space_token,
        events-programme-member-teams-accept sent token, member-event-speaker-claim sent token,
        member-guardian-consents sent token, public-hosting-invitation-resolve sent token,
        public-hosting-invitation-submit sent token, public-hosting-request-open sent token,
        public-hosting-request-resend-confirmation sent token, public-hosting-request-resubmit sent token,
        admin-guest-pass-scan sent token, events-programme-admin-checkin-list-scan sent token,
        admin-event-check-in-resolve sent checkin_token, public-donation-status received status_token,
        public-donation-checkout received status_token, public-pledge-manage received manage_token""",
    "device, station or kiosk sign-in: a personal token is not accepted as that credential": """
        device-adapter-access sent pin, device-adapter-command-ack sent lease_token,
        device-adapter-command-lease received lease_token, device-adapter-job-ack sent lease_token,
        device-adapter-job-lease received lease_token, device-adapter-kiosk-start sent pin,
        device-adapter-session-start sent pin, device-adapter-status sent clear_token,
        device-command-ack sent lease_token, device-command-lease received lease_token,
        device-enrollment-challenge sent token, device-enrollment-complete sent token,
        device-heartbeat sent clear_token, event-check-in-station-roster received checkin_token,
        event-check-in-station-roster received lease_token, event-check-in-station-session sent pin,
        event-check-in-station-sync sent checkin_token, event-check-in-station-sync sent lease_token,
        kiosk-station-session sent pin, push-device-list-create sent token,
        space-display-register received token, admin-machine-type-integration-status received clear_token""",
    "blank for a signed-in caller: only guests are given this link": """
        member-donations received status_token, member-pledges received manage_token,
        member-pledge received manage_token, public-donations received status_token,
        public-donation-pledges received manage_token, public-shop-orders received status_token""",
    "the public key a browser uses, not a secret key": """
        admin-makerspace-telemetry received api_key, browser-firebase-config received api_key,
        public-config received api_key, public-config received password, tenant-bootstrap received api_key""",
    "the printed card's own QR: it opens only the public check page; no token can rotate a member's": """
        member-cards received check_url, admin-staff-cards received check_url,
        admin-staff-cards-bulk-issue received check_url, admin-staff-card received check_url,
        admin-staff-card-reissue received check_url, admin-staff-card-revoke received check_url""",
    "the member's own booking or entry code, read only; no token can replace it": """
        member-activity received checkin_token, member-booking-list received space_token,
        member-booking-cancel received space_token, member-booking-checkout received space_token,
        member-booking-reschedule received space_token""",
    "a one-off upload, import preview or payment step for the caller's own action, which expires": """
        admin-issue-photo-upload received photo_token, member-issue-photo-upload received photo_token,
        public-issue-photo-upload received photo_token,
        events-programme-admin-teams-import-commit sent preview_token,
        events-programme-admin-teams-import-commit received preview_token,
        events-programme-admin-teams-import-preview received preview_token,
        member-payment-mobile-intent received client_secret""",
    "a value the space publishes for a DNS record": "makerspace-verify-domain received token",
    "MachineSerializer leaves the camera address out of every answer to a token (decision 2283)": """
        admin-machine-detail sent camera_feed_url, admin-machine-detail received camera_feed_url,
        admin-machine-image received camera_feed_url, admin-machine-retire received camera_feed_url,
        admin-machine-set-status received camera_feed_url, admin-machine-unretire received camera_feed_url,
        admin-machines sent camera_feed_url, admin-machines received camera_feed_url""",
}
EXEMPT = {tuple(entry.split()): reason for reason, entries in _BY_REASON.items()
          for entry in entries.split(",")}


def _fields(node, components, seen, out, *, skip):
    """Property names, leaving out the ones flagged `skip` (readOnly in requests, writeOnly in responses)."""
    if isinstance(node, dict):
        if "$ref" in node:
            key = node["$ref"].rsplit("/", 1)[1]
            if key not in seen:
                seen.add(key)
                _fields(components[key], components, seen, out, skip=skip)
        for key, value in node.items():
            if key == "properties":
                for name, spec in value.items():
                    if not spec.get(skip):
                        out.add(name)
                        _fields(spec, components, seen, out, skip=skip)
            else:
                _fields(value, components, seen, out, skip=skip)
    elif isinstance(node, list):
        for value in node:
            _fields(value, components, seen, out, skip=skip)
    return out


def route_names():
    def visit(patterns, prefix=""):
        for pattern in patterns:
            route = prefix + str(pattern.pattern)
            if hasattr(pattern, "url_patterns"):
                yield from visit(pattern.url_patterns, route)
            else:
                yield "/" + re.sub(r"<[^>]+>", "{}", route).replace("^", "").replace("$", ""), pattern.name
    return dict(visit(get_resolver().url_patterns))


def open_routes(schema, names, exempt=EXEMPT):
    """``["POST route-name sent|received field"]`` for everything left open, and unnamed paths."""
    components, found = schema.get("components", {}).get("schemas", {}), []
    for path, operations in schema["paths"].items():
        if path.startswith(CLOSED_PREFIXES):
            continue
        name = names.get(re.sub(r"\{[^}]+\}", "{}", path))
        if name is None:
            found.append(f"? {path} unnamed")
            continue
        for method, operation in operations.items():
            write = method not in ("get", "head", "options")
            if name in PLATFORM_ROUTES or routes.named(path, name, write=write):
                continue
            sent = _fields(operation.get("requestBody", {}), components, set(), set(), skip="readOnly") if write else set()
            got = _fields(operation.get("responses", {}), components, set(), set(), skip="writeOnly")
            for direction, fields in (("sent", sent - routes.SECRET_BODY_FIELDS), ("received", got)):
                found += [f"{method.upper()} {name} {direction} {field}" for field in sorted(fields)
                          if SECRET_SHAPED.search(field) and field not in NOT_A_SECRET
                          and (name, direction, field) not in exempt]
    return found
