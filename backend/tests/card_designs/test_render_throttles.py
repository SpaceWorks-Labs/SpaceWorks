from unittest.mock import Mock

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework.settings import api_settings
from rest_framework.throttling import ScopedRateThrottle

from apps.id_programmes import cards
from tests.card_designs.flow_cd_world import override, pair, rich_world
from tests.l3_local.helpers import client

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("route,subject", [
    ("member-card-download", "mc"),
    ("admin-id-programme-card-download", "pc"),
    ("admin-staff-card-download", "sc"),
    ("admin-staff-card-print-face", "sc"),
    ("admin-member-card-print-face", "mc"),
    ("admin-card-design-preview", "design"),
])
def test_synchronous_card_render_rejects_the_next_call(route, subject, settings, monkeypatch):
    w = rich_world("render-throttle")
    w.design = override(w)
    w.space.enabled_features = [*w.space.enabled_features, "membership.card_desk_print"]
    w.space.save(update_fields=["enabled_features"])
    cards.decide(w.sm, w.prog, "approve", [w.pc.pk])
    settings.REST_FRAMEWORK = {
        **settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "card_render": "1/hour"},
    }
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", api_settings.DEFAULT_THROTTLE_RATES)
    render = Mock(return_value=(b"rendered", "image/png", "card.png"))
    preview = Mock(return_value=b"rendered")
    monkeypatch.setattr("apps.card_designs.cards.render", render)
    monkeypatch.setattr("apps.card_designs.rendering.render_png", preview)
    obj = getattr(w, subject)
    if route == "member-card-download":
        api = client(w.mem)
        args = {"kind": "member_card", "card_id": obj.pk}
    else:
        api = client(w.sm)
        args = {"pk": obj.pk}
    url = reverse(route, kwargs=args)
    if subject == "design":
        def call():
            return api.post(url, {"document": obj.document, "format": "png"}, format="json")
    else:
        def call():
            return api.get(url)
    cache.clear()
    try:
        assert pair(call()) == (200, None)
        assert pair(call()) == (429, "throttled")
        assert render.call_count + preview.call_count == 1
    finally:
        cache.clear()
