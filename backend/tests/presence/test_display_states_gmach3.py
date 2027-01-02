"""GAP-MACH3 (decisions 1150/1169): closed states of the staff display and Anthias player routes.

A screen is closed when it has been unpaired (`revoked_at`), a pairing code when it expired or was used; a player
is closed once it is deleted. Every route that names the closed object answers the identical 404 `not_found` and
writes nothing. The live effects are proven in `test_display_admin_routes_cx11b_g6.py` and
`test_anthias_routes_cx11b_g6.py`; these tests add the closed side and the cap.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.secrets import encrypt_value
from apps.presence.display_pairing import digest
from apps.presence.models_anthias import AnthiasPlayer
from apps.presence.models_display import DisplayScreen
from tests.notifications.routes_support_cx11b_g6 import send, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence]


def _screen(space, **fields):
    now = timezone.now()
    values = dict(makerspace=space, token_digest=digest("gmach3-secret"), link_secret_enc=encrypt_value("gmach3-secret"),
                  code_expires_at=now, claimed_at=now, name="Closed screen", panels=["announcement"])
    values.update(fields)
    return DisplayScreen.objects.create(**values)


def _player(space, name="Gone player"):
    return AnthiasPlayer.objects.create(makerspace=space, name=name, host_url="https://player.example.test")


def _is_404(response):
    assert response.status_code == 404, getattr(response, "data", None)
    assert response.data["code"] == "not_found"


def _audit_count(space):
    return AuditLog.objects.filter(makerspace=space, action__startswith="presence.").count()


def test_unpairing_a_screen_once_works_and_every_route_on_the_unpaired_screen_is_the_same_404(settings):
    settings.PUBLIC_APP_BASE_URL = "https://gmach3.example.test"
    space, _actor, client, _stranger, _foreign = world(False, staff=True)
    screen, player = _screen(space), _player(space)
    detail = reverse("admin-presence-display-detail", kwargs={"makerspace_id": space.pk, "pk": screen.pk})
    assert send(client, "delete", detail).status_code == 204
    screen.refresh_from_db()
    revoked_at, version = screen.revoked_at, screen.config_version
    assert revoked_at is not None
    assert AuditLog.objects.filter(makerspace=space, action="presence.display_unpaired").count() == 1
    before = _audit_count(space)
    kw = {"makerspace_id": space.pk, "pk": screen.pk}
    _is_404(send(client, "delete", detail))
    _is_404(send(client, "patch", detail, {"name": "Renamed", "panels": ["announcement"]}))
    _is_404(send(client, "post", reverse("admin-presence-display-rotate", kwargs=kw)))
    _is_404(send(client, "put", reverse("admin-presence-display-players", kwargs=kw), {"player_ids": [player.pk]}))
    screen.refresh_from_db()
    assert (screen.revoked_at, screen.config_version, screen.name) == (revoked_at, version, "Closed screen")
    assert screen.players.count() == 0 and _audit_count(space) == before


@pytest.mark.parametrize("closed", ["expired", "already_claimed", "unpaired"])
def test_claiming_a_code_that_is_not_waiting_is_the_typed_404_and_audits_the_failed_claim(closed):
    space, _actor, client, _stranger, _foreign = world(False, staff=True)
    now = timezone.now()
    fields = {"expired": dict(makerspace=None, pairing_code="GMACH3", code_expires_at=now - timedelta(minutes=1), claimed_at=None),
              "already_claimed": dict(pairing_code="", code_expires_at=now),
              "unpaired": dict(makerspace=None, pairing_code="GMACH3", code_expires_at=now + timedelta(minutes=30),
                               claimed_at=None, revoked_at=now)}[closed]
    screen = _screen(space, **fields)
    response = send(client, "post", reverse("admin-presence-displays", kwargs={"makerspace_id": space.pk}),
                    {"code": "GMACH3", "name": "New", "panels": ["announcement"]})
    assert response.status_code == 404 and response.data["code"] == "invalid_pairing_code"
    after = DisplayScreen.objects.get(pk=screen.pk)
    expected_space = None if "makerspace" in fields else space.pk
    assert (after.makerspace_id, after.name) == (expected_space, "Closed screen")
    assert AuditLog.objects.filter(makerspace=space, action="presence.display_claim_failed").count() == 1
    assert not AuditLog.objects.filter(makerspace=space, action="presence.display_claimed").exists()


def test_every_route_on_a_deleted_anthias_player_is_the_same_404_and_the_foreign_player_is_untouched(settings):
    settings.PUBLIC_APP_BASE_URL = "https://gmach3.example.test"
    space, _actor, client, _stranger, _foreign = world(False, staff=True)
    gone, keep = _player(space), _player(space, "Kept player")
    kw = {"makerspace_id": space.pk, "pk": gone.pk}
    gone.delete()
    before = _audit_count(space)
    _is_404(send(client, "patch", reverse("admin-anthias-player", kwargs=kw), {"name": "Renamed"}))
    _is_404(send(client, "delete", reverse("admin-anthias-player", kwargs=kw)))
    _is_404(send(client, "post", reverse("admin-anthias-player-test", kwargs=kw)))
    _is_404(send(client, "post", reverse("admin-anthias-player-sync", kwargs=kw)))
    assert AnthiasPlayer.objects.get(pk=keep.pk).name == "Kept player" and _audit_count(space) == before


def test_creating_an_eleventh_anthias_player_is_the_typed_409_and_adds_nothing(settings):
    settings.PUBLIC_APP_BASE_URL = "https://gmach3.example.test"
    space, _actor, client, _stranger, _foreign = world(False, staff=True)
    for number in range(10):
        _player(space, f"Player {number}")
    response = send(client, "post", reverse("admin-anthias-players", kwargs={"makerspace_id": space.pk}),
                    {"name": "Eleventh", "host_url": "https://eleventh.example.test"})
    assert response.status_code == 409 and response.data["code"] == "anthias_players_limit"
    assert AnthiasPlayer.objects.filter(makerspace=space).count() == 10
    assert not AuditLog.objects.filter(makerspace=space, action="presence.anthias_player_added").exists()
