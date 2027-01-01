from datetime import datetime, timezone
from types import SimpleNamespace

from apps.bookings import organization_hours


def test_saved_organization_booking_keeps_its_held_minutes_after_a_grant(monkeypatch):
    at = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
    makerspace = SimpleNamespace(pk=1, timezone="UTC")
    organization = SimpleNamespace(pk=2, name="Welding club")
    allowance = SimpleNamespace(makerspace_id=1, makerspace=makerspace, period="none")
    resource = SimpleNamespace(kind="other")
    booking = SimpleNamespace(pk=3, status="confirmed")
    monkeypatch.setattr(organization_hours, "applies", lambda _: True)
    monkeypatch.setattr(organization_hours, "bank", lambda *_, **_more: allowance)
    monkeypatch.setattr(organization_hours, "totals", lambda *_: (180, 60))
    monkeypatch.setattr(
        organization_hours, "live_consumption", lambda _: SimpleNamespace(minutes=-60, period_key="all")
    )

    result = organization_hours.quote_allowance(
        makerspace, resource, organization, {"starts_at": at, "booking": booking}
    )

    assert result["available_minutes"] == 60
    assert result["used_minutes"] == 0
    assert result["allowance_minutes"] == 180
