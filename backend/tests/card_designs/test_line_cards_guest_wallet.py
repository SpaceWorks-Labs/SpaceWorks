from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from apps.card_designs.wallet import guest
from apps.makerspaces.models import GuestPass


@pytest.mark.parametrize("value", ["gp1.²." + "a" * 32, "gp1.12." + "é" * 32, "gp1." + "9" * 19 + "." + "a" * 32])
def test_malformed_wallet_scan_stops_before_a_database_lookup(value):
    assert guest.resolve_token(value) is None
    result = guest.scan(guest.resolve_token(value))
    assert (result["valid"], result["reason"]) == (False, "unknown")


def test_scan_checks_payment_for_the_pass_being_scanned(monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    holder = SimpleNamespace(display_name="Holder", is_active=True, access_status="active")
    row = SimpleNamespace(pk=7, holder=holder, makerspace=object(), status=next(iter(GuestPass.LIVE_STATUSES)),
                          valid_from=now - timedelta(hours=1), valid_until=now + timedelta(hours=1),
                          kind="day", entitlements={})
    monkeypatch.setattr(guest, "guest_passes_on", lambda space: True)
    checked = []

    def payment_cleared(pass_row):
        checked.append(pass_row)
        return False

    monkeypatch.setattr(guest, "payment_cleared", payment_cleared)
    result = guest.scan(row, now=now)
    assert checked == [row]
    assert (result["valid"], result["reason"]) == (False, "unavailable")


def _pass(now, **changes):
    values = {"pk": 7, "makerspace_id": 3, "holder_id": 5, "makerspace": object(), "status": "issued", "kind": "day",
              "holder": SimpleNamespace(display_name="Holder", is_active=True, access_status="active"),
              "valid_from": now - timedelta(hours=1), "valid_until": now + timedelta(hours=1), "entitlements": {}}
    return SimpleNamespace(**{**values, **changes})


def test_the_holder_gets_the_code_the_desk_checks_without_any_wallet(monkeypatch):
    """Decision 2263a: no wallet credentials and no wallet switch are needed for the code on the page."""
    now = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(guest, "guest_passes_on", lambda space: True)
    monkeypatch.setattr(guest, "payment_cleared", lambda row: True)
    monkeypatch.setattr(guest, "feature_enabled", lambda space, key: False)
    row = _pass(now)
    code = guest.code_for(row, now)
    assert guest.TOKEN_SHAPE.fullmatch(code) and code == guest.token_for(row)
    assert guest.platforms_for(row, now) == []


@pytest.mark.parametrize("changes, passes_on, paid", [
    ({"status": "revoked"}, True, True), ({"status": "expired"}, True, True), ({"status": "converted"}, True, True),
    ({"valid_until": datetime(2025, 12, 31, tzinfo=UTC)}, True, True), ({}, False, True), ({}, True, False),
    ({"holder": SimpleNamespace(is_active=True, access_status="suspended")}, True, True)])
def test_a_pass_that_cannot_be_used_shows_no_code(monkeypatch, changes, passes_on, paid):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(guest, "guest_passes_on", lambda space: passes_on)
    monkeypatch.setattr(guest, "payment_cleared", lambda row: paid)
    assert guest.code_for(_pass(now, **changes), now) == ""


def test_only_the_holders_shape_carries_the_code():
    from apps.makerspaces import serializers_guest_passes as shapes

    assert "code" in shapes.HolderPassSerializer().fields
    assert "code" not in shapes.SponsorGuestSerializer().fields
    assert "code" not in shapes.StaffPassSerializer().fields
