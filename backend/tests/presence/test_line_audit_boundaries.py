from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import NotFound

from apps.presence import anthias_client, display_config, guest_guard, services, views_display, views_now_config
from apps.presence.models_anthias import ASSET_ID_MAX_LENGTH
from apps.presence.policy import PresenceError
from apps.presence.renewal import renewal_expiry


@pytest.mark.parametrize("url", ["http://[::1", "https://player.example:0"])
def test_invalid_player_host_has_a_typed_refusal(url):
    with pytest.raises(anthias_client.AnthiasError) as caught:
        anthias_client.clean_host(url)
    assert caught.value.reason == "invalid_host"


def test_player_create_refuses_an_id_that_cannot_fit_its_link(monkeypatch):
    player = SimpleNamespace(host_url="https://player.example", username="", api_version="v2",
                             get_password=lambda: "")
    client = anthias_client.AnthiasClient(player)
    monkeypatch.setattr(client, "_object", lambda *_: {"asset_id": "a" * (ASSET_ID_MAX_LENGTH + 1)})

    with pytest.raises(anthias_client.AnthiasError) as caught:
        client.create({"is_enabled": True, "skip_asset_check": True, "duration": 30})

    assert caught.value.reason == "bad_response"


def test_player_update_uses_one_encoded_asset_path_segment(monkeypatch):
    player = SimpleNamespace(host_url="https://player.example", username="", api_version="v2",
                             get_password=lambda: "")
    client = anthias_client.AnthiasClient(player)
    request = Mock()
    monkeypatch.setattr(client, "_request", request)

    client.update("workshop #1", {"is_enabled": True, "skip_asset_check": True, "duration": 30})

    assert request.call_args.args[:2] == ("PUT", "/api/v2/assets/workshop%20%231")


def test_panel_validation_refuses_nested_input():
    with pytest.raises(PresenceError) as caught:
        display_config.clean_panels([["here_now"]])
    assert caught.value.status_code == 400
    assert caught.value.detail["code"] == "invalid_panels"


def test_unclaimed_display_poll_refuses_at_exact_expiry(monkeypatch):
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    row = SimpleNamespace(makerspace_id=None, code_expires_at=now)
    monkeypatch.setattr(views_display.timezone, "now", lambda: now)
    monkeypatch.setattr(views_display.display_pairing, "resolve", lambda _: row)

    with pytest.raises(NotFound) as caught:
        views_display.state_response("example-display")

    assert caught.value.status_code == 404
    assert caught.value.get_codes() == "not_found"


def test_full_session_cannot_renew_claim_presence_past_its_original_deadline():
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    claim = SimpleNamespace(absolute_expires_at=now + timedelta(minutes=5), revoked_at=None)
    row = SimpleNamespace(ended_at=None, expires_at=claim.absolute_expires_at, event_registration_id=None,
                          created_via_claim_session_id=1, created_via_claim_session=claim)

    assert renewal_expiry(row, object(), now=now, duration_minutes=60) == claim.absolute_expires_at
    with pytest.raises(PresenceError) as caught:
        renewal_expiry(row, object(), now=claim.absolute_expires_at, duration_minutes=60)
    assert caught.value.status_code == 400
    assert caught.value.detail["code"] == "presence_expired"


@pytest.mark.parametrize("method,args", [
    ("start_session", (60,)), ("renew_session", (60,)), ("end_session", ()),
])
def test_presence_writers_lock_account_before_claim(monkeypatch, method, args):
    user, space = object(), SimpleNamespace(pk=1)
    order = Mock()
    order.account.return_value = (user, space)
    order.claim.side_effect = NotFound()
    monkeypatch.setattr(services, "tenant_write", lambda _: nullcontext())
    monkeypatch.setattr(services, "require_member_account", Mock())
    monkeypatch.setattr(services, "_lock_account", order.account)
    monkeypatch.setattr(services, "_claim", order.claim)

    with pytest.raises(NotFound) as caught:
        getattr(services, method)(user, space, *args)

    assert caught.value.status_code == 404
    assert caught.value.get_codes() == "not_found"
    assert [call[0] for call in order.mock_calls] == ["account", "claim"]


def test_now_config_reads_before_values_after_locking_the_makerspace(monkeypatch):
    space = SimpleNamespace(pk=1)
    row = SimpleNamespace(privacy="profiles", save=Mock())
    order = Mock()
    order.lock.return_value = space
    order.read.side_effect = lambda _: {"privacy": row.privacy}
    monkeypatch.setattr(views_now_config, "staff_space", lambda *_, **__: space)
    monkeypatch.setattr(views_now_config, "tenant_write", lambda _: nullcontext())
    monkeypatch.setattr(views_now_config, "lock_makerspace", order.lock)
    monkeypatch.setattr(views_now_config, "require_staff", Mock())
    monkeypatch.setattr(views_now_config, "read", order.read)
    monkeypatch.setattr(views_now_config.SpaceNowConfig.objects, "get_or_create", order.provision)
    monkeypatch.setattr(views_now_config.SpaceNowConfig.objects, "select_for_update",
                        lambda: SimpleNamespace(get=lambda **_: row))
    monkeypatch.setattr(views_now_config.audit, "record", Mock())

    response = views_now_config.StaffNowConfigView().put(
        SimpleNamespace(user=object(), data={"privacy": "counts"}), space.pk,
    )

    assert response.status_code == 200
    assert response.data == {"privacy": "counts"}
    assert [call[0] for call in order.mock_calls][:3] == ["lock", "read", "provision"]


def test_guest_event_waiver_requires_a_live_event_and_module(monkeypatch):
    from apps.events.models import EventRegistration
    from apps.presence.guard import WaiverAcceptanceRequired

    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    user, space, waiver = object(), object(), SimpleNamespace(version="current")
    monkeypatch.setattr(guest_guard.timezone, "now", lambda: now)
    monkeypatch.setattr(guest_guard, "require_waiver", Mock(side_effect=WaiverAcceptanceRequired))
    waiver_lookup = Mock()
    waiver_lookup.return_value.first.return_value = waiver
    monkeypatch.setattr(guest_guard.MakerspaceWaiver.objects, "filter", waiver_lookup)
    registrations = Mock()
    registrations.return_value.exists.return_value = False
    monkeypatch.setattr(EventRegistration.objects, "filter", registrations)
    events_on = Mock(return_value=False)
    monkeypatch.setattr(guest_guard, "module_enabled", events_on)

    with pytest.raises(WaiverAcceptanceRequired) as disabled:
        guest_guard.require_guest_waiver(user, space)
    assert disabled.value.code == "waiver_acceptance_required"
    registrations.assert_not_called()

    events_on.return_value = True
    with pytest.raises(WaiverAcceptanceRequired) as stale:
        guest_guard.require_guest_waiver(user, space)
    assert stale.value.code == "waiver_acceptance_required"
    assert registrations.call_args.kwargs["event__status"] == "published"
    assert registrations.call_args.kwargs["event__ends_at__gt"] == now
