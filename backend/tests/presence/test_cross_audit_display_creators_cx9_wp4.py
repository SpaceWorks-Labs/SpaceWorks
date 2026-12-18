"""Display claim/provision and Anthias creation share actual HTTP quota budgets."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quotas import extra_used
from apps.presence.display_pairing import digest
from apps.presence.models_anthias import AnthiasPlayer
from apps.presence.models_display import DisplayScreen
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.notifications.routes_support_cx11b_g6 import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence]


def setup(native, kinds, limit=1):
    space, actor, client, _, _ = world(native, staff=True)
    space.resource_limit_overrides = {"paired_displays": limit, "anthias_players": limit}
    space.save(update_fields=["resource_limit_overrides"])
    commands = []
    for index, kind in enumerate(kinds):
        if kind == "claim":
            code = "ABCDEF" if index == 0 else "GHJKMN"
            DisplayScreen.objects.create(token_digest=digest("wp4-screen-" + str(index)),
                pairing_code=code, code_expires_at=timezone.now() + timedelta(minutes=30))
            route, body = "admin-presence-displays", {"code": code, "name": "WP4 paired"}
        elif kind == "provision":
            route, body = "admin-presence-display-link", {"name": "WP4 provisioned"}
        else:
            route, body = "admin-anthias-players", {
                "name": "WP4 player " + str(index), "host_url": "https://player.example.test"}
        url = reverse(route, kwargs={"makerspace_id": space.pk})
        commands.append(lambda url=url, body=body: client.post(url, body, format="json"))
    return space, client, commands


def snapshot():
    return (list(DisplayScreen.objects.order_by("pk").values()),
            list(AnthiasPlayer.objects.order_by("pk").values()), AuditLog.objects.count())


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("kinds,key", [(("claim", "provision"), "paired_displays"),
    (("provision", "claim"), "paired_displays"), (("anthias", "anthias"), "anthias_players")])
def test_display_http_mixed_creators_max_next_keep_waiting_proof(kinds, key, native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup(native, kinds)
    maximum = commands[0]()
    assert (maximum.status_code, maximum.data.get("code")) == (201, None), maximum.data
    before = snapshot()
    with no_domain_writes():
        refused = commands[1]()
    assert (refused.status_code, refused.data["code"]) == (409, key + "_quota_reached")
    assert snapshot() == before
    assert extra_used(space, key) == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("kind,key", [("claim", "paired_displays"), ("provision", "paired_displays"),
                                     ("anthias", "anthias_players")])
def test_zero_display_capacity_is_restorable_and_switch_off_keeps_rows(kind, key, native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup(native, (kind,), limit=0)
    before = snapshot()
    with no_domain_writes():
        refused = commands[0]()
    assert (refused.status_code, refused.data["code"]) == (409, key + "_quota_reached")
    assert snapshot() == before
    original = switch(space, "presence")
    with no_domain_writes():
        disabled = commands[0]()
    assert (disabled.status_code, disabled.data["code"]) == (404, "not_found")
    assert snapshot() == before
    switch(space, "presence", original=original)
    space.resource_limit_overrides = {key: 1}
    space.save(update_fields=["resource_limit_overrides"])
    restored = commands[0]()
    assert (restored.status_code, restored.data.get("code")) == (201, None), restored.data
    assert extra_used(space, key) == 1
    action = {"claim": "presence.display_claimed", "provision": "presence.display_provisioned",
              "anthias": "presence.anthias_player_added"}[kind]
    assert AuditLog.objects.filter(action=action, makerspace=space).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("kinds,key", [
    (("claim", "provision"), "paired_displays"),
    (("anthias", "anthias"), "anthias_players"),
])
def test_display_creators_race_for_one_shared_http_slot(kinds, key, native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup(native, kinds)
    outcomes = race(lambda index: commands[index]())
    assert sorted(result.status_code for result in outcomes) == [201, 409]
    assert [result.data["code"] for result in outcomes if result.status_code == 409] == [key + "_quota_reached"]
    assert extra_used(space, key) == 1
    actions = ["presence.display_claimed", "presence.display_provisioned"] if key == "paired_displays" else [
        "presence.anthias_player_added"]
    assert AuditLog.objects.filter(makerspace=space, action__in=actions).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_unpaired_display_revokes_old_secret_and_releases_just_one_slot(native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    # anthias_sync.display_url needs a configured origin to return the secret URL.
    settings.PUBLIC_APP_BASE_URL = "https://wp4-display.example.test"
    space, client, commands = setup(native, ("provision", "provision"))
    created = commands[0]()
    assert (created.status_code, created.data.get("code")) == (201, None)
    row = DisplayScreen.objects.get(pk=created.data["id"])
    old_digest = row.token_digest
    secret = created.data["url"].split("#k=")[1]
    assert created.data["url"] == "https://wp4-display.example.test/display#k=" + secret
    assert old_digest == digest(secret)
    refused = commands[1]()
    assert (refused.status_code, refused.data["code"]) == (409, "paired_displays_quota_reached")
    unpaired = client.delete(reverse("admin-presence-display-detail", kwargs={"makerspace_id": space.pk, "pk": row.pk}))
    assert unpaired.status_code == 204
    row.refresh_from_db()
    assert row.token_digest == old_digest
    assert extra_used(space, "paired_displays") == 0
    assert DisplayScreen.objects.filter(pk=row.pk, revoked_at__isnull=False).count() == 1
    poll = APIClient()
    bodies = []
    for token in (secret, "wp4-never-issued-secret"):
        reply = poll.get(reverse("space-display-state", kwargs={"token": token}))
        assert (reply.status_code, reply.data["code"]) == (404, "not_found")
        bodies.append(reply.data)
    assert bodies[0] == bodies[1]
    restored = commands[1]()
    assert (restored.status_code, restored.data.get("code")) == (201, None)
    assert DisplayScreen.objects.filter(makerspace=space).count() == 2
    assert extra_used(space, "paired_displays") == 1
    assert AuditLog.objects.filter(action="presence.display_unpaired", target_id=str(row.pk)).count() == 1
