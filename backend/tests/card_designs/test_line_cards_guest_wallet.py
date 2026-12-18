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
