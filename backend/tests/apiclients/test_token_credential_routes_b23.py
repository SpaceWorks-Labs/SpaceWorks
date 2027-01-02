"""A personal or OAuth token never reaches a route that mints or changes a credential (backend-B23 F1).

What the whole API schema must satisfy is in `test_token_secret_schema_b23.py`.
"""
import pytest
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.apiclients import person_credential_routes as routes
from apps.apiclients import person_scopes

def _admit(path, name, method="post", body=None, fmt="json"):
    factory = APIRequestFactory()
    make = getattr(factory, method)
    raw = make(path, body, format=fmt) if body is not None else make(path)
    raw.resolver_match = type("Match", (), {"url_name": name})()
    request = Request(raw, parsers=[JSONParser(), MultiPartParser()])
    person_scopes.admit(request, {"staff:read", "staff:write"}, 1)
    return request


@pytest.mark.parametrize("name", [
    "admin-adapter-credentials", "admin-notification-destination-rotate-secret", "admin-adapter-webhook-rotate",
    "admin-device-enrollment-create", "admin-event-check-in-station-rotate", "admin-event-check-in-station-reveal",
    "admin-member-claim-code-list-create", "admin-user-reset-password", "admin-kiosk-station-list-create",
])
def test_a_staff_token_is_refused_on_credential_routes(name):
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspace/1/thing", name)


MEMBER_LINKS = ["member-card-rotate-link", "member-booking-rotate-checkin", "member-booking-feed-settings",
                "member-event-calendar-feed", "member-personal-calendar-feed",
                "events-programme-member-teams-invite", "kiosk-station-operator-lease"]


@pytest.mark.parametrize("name", ["contract-channels", "contract-channel", "admin-event-check-in-offline-roster",
                                  "admin-event-badge-desk"])
def test_a_staff_token_cannot_read_signed_callbacks_or_every_pass_token(name):
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspace/1/thing", name, "get")


@pytest.mark.parametrize("field", ["bot_token", "client_secret", "webhook_token", "bounce_secret"])
def test_a_staff_token_cannot_set_a_chat_or_bounce_secret(field):
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspaces/1", "notification-install", "post", {field: "x"})


@pytest.mark.parametrize("name", MEMBER_LINKS)
def test_no_token_creates_or_replaces_a_members_own_link(name):
    for path in ("/api/v1/member/thing", "/api/v1/public/space/thing"):
        with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
            _admit(path, name)
    assert not routes.named("/api/v1/member/thing", name, write=False)


def test_messaging_settings_are_closed_even_to_read():
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspace/1/messaging-settings", "messaging-settings", "get")


@pytest.mark.parametrize("name", ["public-booking-submit", "member-booking-cancel", "member-booking-reschedule",
                                  "member-event-registration-cancel"])
def test_booking_and_registering_with_a_token_stay_open(name):
    assert not routes.named("/api/v1/public/space/thing", name, write=True)


@pytest.mark.parametrize("fmt", ["json", "multipart"])
def test_a_staff_token_cannot_set_a_secret_on_a_settings_route(fmt):
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspaces/1", "admin-makerspace-detail", "patch", {"smtp_password": "x"}, fmt)


def test_an_ordinary_body_is_still_readable_after_the_check(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.origin_scope_routes.request_route_targets",
                        lambda request: ("", [1], False, True))
    request = _admit("/api/v1/admin/makerspaces/1", "admin-makerspace-detail", "patch", {"name": "New"})
    assert request.data == {"name": "New"}
