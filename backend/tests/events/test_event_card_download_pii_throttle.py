from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from django.core.cache.backends.locmem import LocMemCache
from django.urls import reverse
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts import pii_access
from apps.accounts.models import User
from tests.l3_local.helpers import client
from tests.parity_0120.e_b2.helpers import issue_cards, live_event, publish_badge, register
from tests.refusal_helpers_mod2b import error_code, refused

pytestmark = pytest.mark.django_db


def test_event_card_download_requires_pii_window_and_throttles_per_user(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    monkeypatch.setattr(ScopedRateThrottle, "timer", staticmethod(now.timestamp))
    cache = LocMemCache("event-card-download", {})
    cache.clear()
    monkeypatch.setattr(ScopedRateThrottle, "cache", cache)
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "card_render": "2/hour"})

    space, event, staff = live_event("event-download-pii")
    publish_badge(space, event, staff)
    _, registration = register(space, event)
    card = issue_cards(event)[registration.pk]
    admin = User.objects.create_superuser("event-card-download-root", email="root@example.test", password="strong-password")
    render = Mock(return_value=(b"rendered", "image/png", "card.png"))
    monkeypatch.setattr("apps.card_designs.cards.render", render)
    url = reverse("admin-event-id-card-download", kwargs={"pk": card.pk})
    api = client(admin)

    refused(api.get(url, {"format": "png"}), 403, "pii_access_required")
    render.assert_not_called()
    pii_access.open_grant(admin, space, "Review this card for the makerspace")
    allowed = api.get(url, {"format": "png"})
    assert (allowed.status_code, error_code(allowed)) == (200, None)
    assert (allowed["Content-Type"], allowed.content) == ("image/png", b"rendered")
    refused(api.get(url, {"format": "png"}), 429, "throttled")
    assert render.call_count == 1

    staff_response = client(staff).get(url, {"format": "png"})
    assert (staff_response.status_code, error_code(staff_response)) == (200, None)
    assert render.call_count == 2
