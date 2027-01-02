"""aud-security F2: a capability carried in a path never reaches a log line, whatever the response status."""

import logging
import re

import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import get_resolver
from rest_framework.permissions import AllowAny

from apps.events.middleware import CalendarFeedLogRedactionMiddleware, redact_bearer_uri
from apps.integrations.notification_media_secrets import redact_media_uri
from config.log_setup import RequestIdFilter

TOKEN = "Zq3" + "x" * 40
SEGMENT = re.compile(r"<(?:\w+:)?(\w+)>")
#: A path value named like a secret that is printed on a poster or names a public page or webhook address.
PUBLIC_VALUES = {
    "public-event-short-code", "public-event-short-code-share", "public-event-code-share", "public-event-cover-share",
    "stripe-webhook", "razorpay-webhook",
}


def _routes(patterns=None, prefix="/"):
    for entry in get_resolver().url_patterns if patterns is None else patterns:
        route = prefix + str(entry.pattern)
        if hasattr(entry, "url_patterns"):
            yield from _routes(entry.url_patterns, route)
        else:
            yield route, entry


def _bearer_routes():
    for route, entry in _routes():
        names = SEGMENT.findall(route)
        cls = getattr(entry.callback, "cls", None)
        open_view = cls is None or AllowAny in getattr(cls, "permission_classes", [])
        # A signed-in route may carry a bearer too, but only the string ones are secrets there.
        if {"token", "raw_token", "code"} & set(names) and route.startswith("/api/") \
                and (open_view or "<str:token>" in route) and entry.name not in PUBLIC_VALUES:
            yield entry.name, route


def _filled(route):
    return SEGMENT.sub(lambda match: TOKEN if match[1] in ("token", "raw_token", "code") else "7", route)


def test_every_route_with_a_bearer_in_its_path_is_redacted():
    routes = list(_bearer_routes())
    assert len(routes) > 15
    leaking = [name for name, route in routes if TOKEN in redact_media_uri(redact_bearer_uri(_filled(route)))]
    assert leaking == []


@pytest.mark.parametrize("path", [
    f"/api/v1/data-exports/download/7/{TOKEN}", f"/api/v1/backups/download/7/{TOKEN}",
    f"/api/v1/public/pay/{TOKEN}/checkout", f"/api/v1/public/requests/{TOKEN}/status"])
def test_error_lines_and_access_lines_hide_the_live_token(path):
    record = logging.LogRecord("django.request", logging.ERROR, "", 0, "Service Unavailable: %s", (path,), None)
    record.request = RequestFactory().get(path)
    assert RequestIdFilter().filter(record)
    assert TOKEN not in record.getMessage() and TOKEN not in str(record.request)
    assert "[redacted]" in record.getMessage()
    request = RequestFactory().get(path, RAW_URI=path)
    CalendarFeedLogRedactionMiddleware(lambda _request: HttpResponse(status=503))(request)
    assert TOKEN not in request.path + request.path_info + request.META["PATH_INFO"] + request.META["RAW_URI"]


def test_ordinary_paths_are_left_alone():
    for path in ("/api/v1/public/hub/inventory/", "/api/v1/admin/payments/12", "/api/v1/wallet/apple/v1/log"):
        assert redact_bearer_uri(path) == path


@pytest.mark.parametrize("path", [
    f"/api/v1/public/m/hub/shop/orders/{TOKEN}/", f"/api/v1/public/technician-opt-in/{TOKEN}",
    f"/api/v1/public/hub/membership-invites/{TOKEN}", f"/api/v1/public/pay/{TOKEN}",
    f"/api/v1/public/requests/{TOKEN}/status"])
@pytest.mark.parametrize("status", [200, 404])
def test_what_a_link_opens_is_never_cached(path, status):
    """aud-security F9."""
    response = CalendarFeedLogRedactionMiddleware(lambda _request: HttpResponse(status=status))(RequestFactory().get(path))
    assert response["Cache-Control"] == "private, no-store"
