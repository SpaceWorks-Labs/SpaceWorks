"""Every display creator pair and the Anthias hard cap share tenant capacity."""
import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quotas import extra_used
from apps.presence.models_anthias import AnthiasPlayer
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.presence.test_cross_audit_display_creators_cx9_wp4 import setup

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_presence]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("kinds", [("claim", "claim"), ("provision", "provision"), ("provision", "claim")])
def test_remaining_display_creator_pairs_share_the_last_slot(native, kinds, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup(native, kinds)
    results = race(lambda index: commands[index]())
    assert sorted(result.status_code for result in results) == [201, 409]
    assert [result.data["code"] for result in results if result.status_code == 409] == ["paired_displays_quota_reached"]
    assert extra_used(space, "paired_displays") == 1
    assert AuditLog.objects.filter(makerspace=space,
        action__in=["presence.display_claimed", "presence.display_provisioned"]).count() == 1


@pytest.mark.parametrize("native", [False, True])
def test_unlimited_configured_quota_still_serializes_the_ten_player_cap(native, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup(native, ("anthias", "anthias"), limit=None)
    for index in range(9):
        AnthiasPlayer.objects.create(makerspace=space, name="Retained " + str(index),
                                     host_url="https://retained.example.test")
    retained = list(AnthiasPlayer.objects.filter(makerspace=space).order_by("pk").values())
    results = race(lambda index: commands[index]())
    assert sorted(result.status_code for result in results) == [201, 409]
    assert [result.data["code"] for result in results if result.status_code == 409] == ["anthias_players_limit"]
    assert AnthiasPlayer.objects.filter(makerspace=space).count() == 10
    assert list(AnthiasPlayer.objects.filter(pk__in=[row["id"] for row in retained]).order_by("pk").values()) == retained
    assert AuditLog.objects.filter(makerspace=space, action="presence.anthias_player_added").count() == 1
