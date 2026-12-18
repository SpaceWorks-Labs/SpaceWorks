from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from rest_framework.exceptions import ValidationError

from apps.bookings import booking_authority, broadcasts, confirmation_invites, queue_filters, response_money, services_recurrence
from apps.bookings.models import Booking
from apps.bookings.serializers_public import PublicBookingResponseSerializer
from apps.bookings.staff_availability import display_range
from apps.bookings import views_accessible_spaces


def test_today_excludes_reservations_ending_at_local_midnight(monkeypatch):
    space = SimpleNamespace(timezone="America/New_York")
    now = datetime(2026, 3, 8, 16, tzinfo=timezone.utc)
    monkeypatch.setattr(queue_filters.timezone, "now", lambda: now)
    monkeypatch.setattr(queue_filters.Makerspace.objects, "get", lambda **_: space)
    rows = Mock()

    queue_filters.queue_window(rows, 1, "today")

    rows.filter.assert_called_once_with(
        starts_at__lt=datetime(2026, 3, 9, 4, tzinfo=timezone.utc),
        ends_at__gt=datetime(2026, 3, 8, 5, tzinfo=timezone.utc),
    )


def test_availability_window_ending_at_midnight_does_not_include_next_day():
    space = SimpleNamespace(timezone="America/New_York")
    start = datetime(2026, 3, 9, 3, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)

    assert display_range(space, start, end) == (datetime(2026, 3, 8, 5, tzinfo=timezone.utc), end)


def test_recurrence_keeps_elapsed_duration_across_daylight_saving_change(monkeypatch):
    from apps.audit import services as audit
    from apps.makerspaces import guards

    zone = ZoneInfo("America/New_York")
    start = datetime(2026, 3, 8, 1, 30, tzinfo=zone)
    end = datetime(2026, 3, 8, 3, 30, tzinfo=zone)
    tenant = SimpleNamespace(timezone=zone.key)
    space = SimpleNamespace(pk=1, makerspace=tenant, is_active=True)
    monkeypatch.setattr(services_recurrence, "_locked_space", lambda _: space)
    monkeypatch.setattr(guards, "require_module_locked", lambda *_: tenant)
    monkeypatch.setattr(booking_authority, "require", Mock())
    monkeypatch.setattr(services_recurrence, "feature_enabled", lambda *_: True)
    monkeypatch.setattr(services_recurrence, "create_booking", Mock(return_value=SimpleNamespace(pk=1, status="confirmed")))
    monkeypatch.setattr(audit, "record", Mock())

    result = services_recurrence.create_recurring_bookings.__wrapped__(
        space, actor=None, starts_at=start, ends_at=end, count=2,
    )

    assert result[0]["starts_at"] == start.astimezone(timezone.utc)
    assert result[0]["ends_at"] == end.astimezone(timezone.utc)
    assert result[1]["ends_at"] - result[1]["starts_at"] == timedelta(hours=1)


def test_accessible_space_filter_refuses_overflowing_decimal(monkeypatch):
    monkeypatch.setattr(booking_authority, "spaces_for", Mock())
    monkeypatch.setattr(views_accessible_spaces, "origin_scoped_makerspace_id", lambda _: None)
    request = SimpleNamespace(user=object(), query_params={"makerspace_id": "9" * 5_000})

    with pytest.raises(ValidationError) as caught:
        views_accessible_spaces.AccessibleSpaceListView().get(request)

    assert caught.value.status_code == 400
    assert caught.value.get_codes() == {"makerspace_id": "invalid"}


@pytest.mark.parametrize("state,total,expected", [
    ("pending", "12.50", "12.50"), ("cancelled", "12.50", None), ("pending", "NaN", None),
])
def test_booking_money_reads_the_ledger_once_and_uses_only_live_pending_quotes(monkeypatch, state, total, expected):
    lookup = Mock()
    lookup.return_value.first.return_value = None
    monkeypatch.setattr(response_money.Payment.objects, "filter", lookup)
    monkeypatch.setattr(response_money, "charge_tracking_enabled", lambda *_: True)
    monkeypatch.setattr(response_money, "online_payments_enabled", lambda *_: False)
    monkeypatch.setattr(PublicBookingResponseSerializer, "get_confirmation_available", lambda *_: False)
    booking = SimpleNamespace(member_id=1, pk=2, space=SimpleNamespace(makerspace=object()),
                              status=state, pricing_snapshot={"total": total, "currency": "GBP"})

    result = PublicBookingResponseSerializer(booking).data

    lookup.assert_called_once()
    assert result["amount_due"] == expected
    assert result["currency"] == ("gbp" if expected else None)
    assert result["pay_online"] is False


def test_booking_broadcast_checks_parent_modules_before_the_feature(monkeypatch):
    from apps.makerspaces.guards import SurfaceOff, module_off

    tenant = SimpleNamespace(refresh_from_db=Mock())
    resource = SimpleNamespace(makerspace=tenant, makerspace_id=1, refresh_from_db=Mock())
    campaign = SimpleNamespace(space=resource, makerspace_id=1)
    monkeypatch.setattr(booking_authority, "require", Mock())
    monkeypatch.setattr(broadcasts, "require_module", Mock(side_effect=module_off("notifications")))
    feature = Mock()
    monkeypatch.setattr(broadcasts, "require_feature", feature)

    with pytest.raises(SurfaceOff) as caught:
        broadcasts.authorize(campaign, object())

    assert caught.value.status_code == 404
    assert caught.value.detail["code"] == "module_disabled"
    assert caught.value.detail["module"] == "notifications"
    feature.assert_not_called()


def test_stale_confirmation_does_not_attach_the_new_calendar_revision(monkeypatch):
    envelope = SimpleNamespace(audience="requester", event="cancelled", source_id="1",
                               recipient_id=2, makerspace_id=3, revision="4")
    lookup = Mock()
    lookup.return_value.filter.return_value.first.return_value = SimpleNamespace(calendar_sequence=5)
    monkeypatch.setattr(Booking.objects, "select_related", lookup)
    build = Mock()
    monkeypatch.setattr(confirmation_invites, "invite_bytes", build)

    assert confirmation_invites.attachments(envelope) == ()
    lookup.return_value.filter.assert_called_once_with(pk="1", member_id=2, space__makerspace_id=3)
    build.assert_not_called()
