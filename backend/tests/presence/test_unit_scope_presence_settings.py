"""unit-scope-wider-3 F1 (decision 2296): presence privacy, the now page, screens and players belong to the whole space.

Staff limited to one unit may read these settings and change none of them.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts import rbac
from apps.presence import policy, views_anthias, views_staff
from apps.presence.display_pairing import digest
from apps.presence.models import PresenceSettings
from apps.presence.models_anthias import AnthiasPlayer, SpaceNowConfig
from apps.presence.models_display import DisplayScreen
from apps.presence.views_display_admin import (
    DisplayDetailView, DisplayListClaimView, DisplayProvisionView, DisplayRotateLinkView,
)
from apps.presence.views_now_config import StaffNowConfigView
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, forbids, limits, refused, three  # noqa: F401

A = rbac.Action
pytestmark = pytest.mark.area_presence

WRITES = [
    (views_staff.PresencePrivacyView, "patch"), (StaffNowConfigView, "put"),
    (DisplayListClaimView, "post"), (DisplayDetailView, "patch"), (DisplayDetailView, "delete"),
    (DisplayProvisionView, "post"), (DisplayRotateLinkView, "post"),
    (views_anthias.AnthiasPlayersView, "post"), (views_anthias.AnthiasPlayerDetailView, "patch"),
    (views_anthias.AnthiasPlayerDetailView, "delete"), (views_anthias.AnthiasPlayerTestView, "post"),
    (views_anthias.AnthiasPlayerSyncView, "post"), (views_anthias.DisplayPlayersView, "put"),
]


@pytest.mark.parametrize("view,method", WRITES, ids=lambda value: getattr(value, "__name__", value))
def test_every_settings_write_is_refused_before_the_body_is_read(view, method, limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views_staff, "get_object_or_404", lambda *_a, **_k: SPACE)
    monkeypatch.setattr(views_staff, "servable_queryset", lambda: None)
    monkeypatch.setattr(views_staff, "require_enabled", lambda space: None)
    monkeypatch.setattr(rbac, "scope_by_action_or_local_staff", lambda *_a, **_k: None)
    monkeypatch.setattr(view, "get_throttles", lambda self: [])
    limits.narrow = {A.MANAGE_MAKERSPACE}
    request = getattr(APIRequestFactory(), method)("/", {}, format="json")
    force_authenticate(request, user=ACTOR)
    kwargs = {"makerspace_id": SPACE.pk}
    if view in (DisplayDetailView, DisplayRotateLinkView, views_anthias.AnthiasPlayerDetailView,
                views_anthias.AnthiasPlayerTestView, views_anthias.AnthiasPlayerSyncView,
                views_anthias.DisplayPlayersView):
        kwargs["pk"] = 1
    answer = view.as_view(permission_classes=[])(request, **kwargs)
    assert answer.status_code == 403 and answer.data["code"] == "unit_scope_forbids"


def test_the_services_refuse_too_and_day_to_day_presence_work_stays(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(policy, "require_enabled", lambda space: None)
    policy.require_staff(ACTOR, SPACE, settings=True)
    limits.narrow = {A.MANAGE_MAKERSPACE, A.MANAGE_MEMBERS}
    assert refused(policy.require_staff, ACTOR, SPACE, settings=True)
    policy.require_staff(ACTOR, SPACE)


@pytest.mark.django_db(transaction=True)
def test_routes_change_nothing_for_a_limited_lead_and_work_for_the_whole_space(settings, monkeypatch):
    settings.PUBLIC_APP_BASE_URL = "https://screens.example.test"
    monkeypatch.setattr(views_anthias.anthias_sync, "test_player", lambda player: (True, "", "v2", "1"))
    monkeypatch.setattr(views_anthias.anthias_sync, "sync_player", lambda player, actor=None: player)
    world, lead, boss, _ = three("wider3-presence", "presence.public_display", "display.anthias_push",
                                 modules=("presence",))
    space, now = world.space, timezone.now()
    PresenceSettings.objects.get_or_create(makerspace=space)
    screen = DisplayScreen.objects.create(makerspace=space, name="Door", token_digest=digest("wider3-secret"),
        code_expires_at=now, claimed_at=now, panels=["announcement"])
    DisplayScreen.objects.create(token_digest=digest("wider3-free"), pairing_code="ABCDEF",
        code_expires_at=now + timedelta(minutes=30), panels=["announcement"])
    player = AnthiasPlayer.objects.create(makerspace=space, name="Hall", host_url="https://player.example.test")
    url = lambda name, pk=None: reverse(name, kwargs={"makerspace_id": space.pk, **({"pk": pk} if pk else {})})
    config = {"name": "New name", "panels": ["announcement"], "announcement": "Hello"}
    calls = [
        ("patch", url("admin-presence-privacy"), {"show_names": False}),
        ("put", url("admin-presence-now-config"), {"sections": ["events"]}),
        ("post", url("admin-presence-displays"), {"code": "ABCDEF", **config}),
        ("patch", url("admin-presence-display-detail", screen.pk), config),
        ("post", url("admin-presence-display-link"), config),
        ("put", url("admin-presence-display-players", screen.pk), {"player_ids": []}),
        ("post", url("admin-presence-display-rotate", screen.pk), {}),
        ("post", url("admin-anthias-players"), {"name": "Lab", "host_url": "https://lab.example.test"}),
        ("patch", url("admin-anthias-player", player.pk), {"name": "Foyer"}),
        ("post", url("admin-anthias-player-test", player.pk), {}),
        ("post", url("admin-anthias-player-sync", player.pk), {}),
        ("delete", url("admin-anthias-player", player.pk), {}),
        ("delete", url("admin-presence-display-detail", screen.pk), {}),
    ]
    state = lambda: (
        list(PresenceSettings.objects.values()), list(SpaceNowConfig.objects.values()),
        list(DisplayScreen.objects.order_by("pk").values()), list(AnthiasPlayer.objects.order_by("pk").values()))
    before = state()
    for method, path, body in calls:
        assert forbids(getattr(lead, method)(path, body, format="json")), (method, path)
    assert state() == before
    for name in ("admin-presence-privacy", "admin-presence-now-config", "admin-presence-displays",
                 "admin-anthias-players"):
        assert lead.get(url(name)).status_code == 200, name
    monkeypatch.setattr(views_anthias.anthias_sync, "_claim_player_sync", lambda *_a, **_k: None)
    monkeypatch.setattr(views_anthias.anthias_sync, "remove_player_assets", lambda player: [])
    monkeypatch.setattr(views_anthias.anthias_sync, "schedule_sync", lambda *_a, **_k: None)
    for method, path, body in calls:
        answer = getattr(boss, method)(path, body, format="json")
        assert answer.status_code in (200, 201, 204), (method, path, answer.content)
