from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from django.core.cache.backends.locmem import LocMemCache
from django.urls import reverse
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts import pii_access
from apps.accounts.models import User
from tests.l3_local.helpers import card_space, client, issue, manager, member
from tests.refusal_helpers_mod2b import error_code, refused

pytestmark = pytest.mark.django_db


def test_admin_member_card_download_requires_pii_window_and_throttles_per_user(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    monkeypatch.setattr(ScopedRateThrottle, "timer", staticmethod(now.timestamp))
    cache = LocMemCache("legacy-member-card-download", {})
    cache.clear()
    monkeypatch.setattr(ScopedRateThrottle, "cache", cache)
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "card_render": "2/hour"})

    space = card_space("legacy-member-download-pii")
    staff = manager(space)
    _, membership = member(space)
    card = issue(space, membership, by=staff)
    admin = User.objects.create_superuser("legacy-member-card-download-root", email="root@example.test", password="strong-password")
    render = Mock(return_value=(b"rendered", "image/png", "card.png"))
    monkeypatch.setattr("apps.card_designs.cards.render", render)
    url = reverse("admin-member-card-download", kwargs={"pk": card.pk})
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
