import re

from django.utils.cache import patch_vary_headers
from apps.constants import PRIVATE_NO_STORE


_PRIVATE_EVENT_ROUTES = frozenset({
    "public-event-organization-eligibility", "member-collaborative-events",
})


def private_event_response(request, response):
    """Apply privacy to success AND errors without overriding DRF auth hooks."""
    match = getattr(request, "resolver_match", None)
    if match and match.view_name in _PRIVATE_EVENT_ROUTES:
        response["Cache-Control"] = PRIVATE_NO_STORE
        patch_vary_headers(response, ("Cookie", "Authorization"))
    return response


_FEED_PATH = re.compile(
    r"(/api/v1/(?:public/[^/\s]+/(?:event-calendar|bookings/calendar|calendar/shifts|calendar/mine)|"
    r"admin/makerspaces/[0-9]+/maintenance/feed)/)[^/?\s]+(\.ics)"
)
# Compatibility export; shared HMAC infrastructure imports the core helper.
from apps.makerspaces.calendar_bearers import is_calendar_feed_bearer_path


# Decision 335(d): the deprecated display-screen poll still carries the screen's secret in its path.
_DISPLAY_PATH = re.compile(r"(/api/v1/space-displays/)[^/?\s]+(/state/)")


# aud-security F2: every other route whose path itself is the capability. A route that takes a bearer in its path
# belongs here; `tests/test_bearer_path_redaction_aud_security.py` walks the URL configuration for new ones.
_BEARER_PATH = re.compile(
    r"(/api/v1/(?:data-exports/download/[^/\s]+|backups/download/[^/\s]+|backups/selfhost-moves/[^/\s]+|"
    r"public/pay|public/donation-links|public/pledge-links|public/technician-opt-in|public/card-verifications|"
    r"public/m/[^/\s]+/shop/orders|public/[^/\s]+/membership-invites|public/requests|"
    r"public/machine-service(?:/3d-printer)?/requests|notifications/unsubscribe|wallet/guest-pass|"
    r"admin/card-verifications|(?:[a-z-]+/)?ticket-(?:claims|transfers))/)[^/?\s]+")


def redact_calendar_feed_uri(value):
    return _FEED_PATH.sub(r"\1[redacted]\2", value or "")


def redact_bearer_uri(value):
    """Every path-borne bearer hidden from logs: calendar feeds, display screens and one-use or emailed links."""
    value = _DISPLAY_PATH.sub(r"\1[redacted]\2", redact_calendar_feed_uri(value))
    return _BEARER_PATH.sub(r"\1[redacted]", value)


class CalendarFeedLogRedactionMiddleware:
    """Remove bearer tokens carried in a path from WSGI/Gunicorn request-line logging."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from apps.integrations.notification_media_secrets import redact_media_uri
        raw_uri = request.META.get("RAW_URI")
        if raw_uri:
            request.META["RAW_URI"] = redact_media_uri(redact_bearer_uri(raw_uri))
        feed_path = request.path_info if (is_calendar_feed_bearer_path(request.path_info)
            or redact_bearer_uri(request.path_info) != request.path_info
            or redact_media_uri(request.path_info) != request.path_info) else None
        try:
            response = private_event_response(request, self.get_response(request))
            # The URL is the credential, so what it opens may never sit in a browser or proxy cache (aud-security F9).
            if redact_media_uri(request.path_info) != request.path_info or _BEARER_PATH.search(request.path_info):
                response["Cache-Control"] = PRIVATE_NO_STORE
            return response
        finally:
            # Resolution and the view need the real token. Access/error logging happens
            # after the response, so replace every request-line source only on unwind.
            if feed_path:
                redacted = redact_media_uri(redact_bearer_uri(feed_path))
                request.path = redacted
                request.path_info = redacted
                request.META["PATH_INFO"] = redacted
