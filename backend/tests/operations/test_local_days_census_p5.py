"""Census part 5: days, months and years are the space's own; no PostgreSQL needed."""
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

UTC = timezone.utc


def _space(zone):
    return SimpleNamespace(pk=1, timezone=zone, opening_hours={})


@pytest.mark.parametrize("zone,joined,year", [
    ("Asia/Kolkata", datetime(2026, 12, 31, 20, 30, tzinfo=UTC), "2027"),
    ("America/New_York", datetime(2027, 1, 1, 2, 0, tzinfo=UTC), "2026"),
])
def test_member_number_year_is_the_spaces_year(zone, joined, year):
    from apps.makerspaces.membership_number import display_number

    membership = SimpleNamespace(member_number=7, created_at=joined, makerspace=_space(zone), makerspace_id=1)
    assert display_number(membership, "M-{year}-{number:3}") == f"M-{year}-007"


@pytest.mark.parametrize("zone,made,day", [
    ("Asia/Kolkata", datetime(2026, 12, 26, 20, 0, tzinfo=UTC), date(2026, 12, 27)),
    ("America/New_York", datetime(2026, 11, 2, 4, 30, tzinfo=UTC), date(2026, 11, 1)),
])
def test_scheduled_report_file_is_named_after_the_spaces_day(monkeypatch, zone, made, day):
    from apps.operations import serializers_report_schedules as module

    seen = []
    monkeypatch.setattr(module, "signed_download_url", lambda key, when: seen.append(when) or "url")
    monkeypatch.setattr(module, "REPORT_REGISTRY", {})
    delivery = SimpleNamespace(object_key="k", created_at=made,
                               schedule=SimpleNamespace(report_key="r", makerspace=_space(zone)))
    serializer = SimpleNamespace(context={}, _kept=lambda _: True, get_download_withheld=lambda _: False)
    assert module.ReportDeliverySerializer.get_download_url(serializer, delivery) == "url"
    assert seen == [day]


@pytest.mark.parametrize("zone,now,first,starts", [
    ("Asia/Kolkata", datetime(2026, 11, 30, 21, 30, tzinfo=UTC), date(2026, 12, 1),
     datetime(2026, 11, 30, 18, 30, tzinfo=UTC)),
    # The clocks moved on 29 March: April starts at 23:00 UTC the day before.
    ("Europe/London", datetime(2026, 4, 15, 12, 0, tzinfo=UTC), date(2026, 4, 1),
     datetime(2026, 3, 31, 23, 0, tzinfo=UTC)),
    # The clocks moved on 1 November, after local midnight: the month starts four hours behind UTC.
    ("America/New_York", datetime(2026, 11, 1, 12, 0, tzinfo=UTC), date(2026, 11, 1),
     datetime(2026, 11, 1, 4, 0, tzinfo=UTC)),
])
def test_card_report_default_window_is_the_spaces_month(monkeypatch, zone, now, first, starts):
    from apps.operations import reports_cards
    from apps.operations.report_date_ranges import range_days

    manager = MagicMock()
    manager.get.return_value = _space(zone)
    monkeypatch.setattr(reports_cards.Makerspace, "objects", manager)
    window = reports_cards._this_month(1, now)
    assert window[0] == starts and window[0].date() == first
    assert range_days(window)[0] == first


@pytest.mark.parametrize("zone", ["Asia/Kolkata", "America/New_York", "Europe/London"])
def test_term_ending_at_monday_midnight_belongs_to_the_week_before(monkeypatch, zone):
    from apps.makerspaces.local_time import local_day_bounds
    from apps.operations import reports_membership_l4_lists as module

    space, now = _space(zone), datetime(2026, 10, 21, 12, 0, tzinfo=UTC)  # a Wednesday before the change
    # The last covered day is Sunday 1 November; the end is the next local midnight.
    term = SimpleNamespace(status="active", is_lifetime=False,
                           ends_at=local_day_bounds(space, date(2026, 11, 2))[0])
    monkeypatch.setattr(module, "_space", lambda _: space)
    monkeypatch.setattr(module, "scoped_member_ids", lambda *_: None)
    monkeypatch.setattr(module, "_latest_terms", lambda *_: {1: term})
    monkeypatch.setattr(module, "renewal_forecast_basis", lambda _: ("INR", 5))
    rows = module.build_membership_expiry_calendar(1, now=now).records
    assert [row["week_start"] for row in rows if row["terms_ending"]] == ["2026-10-26"]


def _allow_dashboard(monkeypatch):
    from apps.operations import dashboard_attention as module

    monkeypatch.setattr(module, "module_enabled", lambda *_: True)
    monkeypatch.setattr(module.rbac, "can", lambda *_: True)
    monkeypatch.setattr(module.rbac, "scope_by_action", lambda actor, action, rows, **_: rows)
    return module


@pytest.mark.parametrize("zone", ["Asia/Kolkata", "America/New_York"])
def test_what_ended_at_local_midnight_is_not_today(monkeypatch, zone):
    from apps.bookings.models import Booking
    from apps.bookings.models_departure import BookingIssue
    from apps.events.models import Event, EventRegistration
    from apps.makerspaces.local_time import local_day_bounds

    module = _allow_dashboard(monkeypatch)
    monkeypatch.setattr(module, "feature_enabled", lambda *_: False)
    events, bookings = MagicMock(), MagicMock()
    monkeypatch.setattr(Event, "objects", events)
    monkeypatch.setattr(EventRegistration, "objects", MagicMock())
    monkeypatch.setattr(Booking, "objects", bookings)
    monkeypatch.setattr(BookingIssue, "objects", MagicMock())
    monkeypatch.setattr(module, "item", lambda *a, **k: a)
    space, now = _space(zone), datetime(2026, 11, 1, 15, 0, tzinfo=UTC)
    midnight = local_day_bounds(space, date(2026, 11, 1))[0]
    module.events(None, space, now)
    assert events.filter.call_args.kwargs["ends_at__gt"] == midnight
    module.bookings(None, space, now)
    today = bookings.filter.return_value.filter.call_args_list
    assert any(call.kwargs.get("ends_at__gt") == midnight for call in today)


def test_procurement_report_buckets_by_the_spaces_days(monkeypatch):
    from apps.procurement import reports as module

    space, manager, seen = _space("Asia/Kolkata"), MagicMock(), {}
    manager.get.return_value = space
    monkeypatch.setattr(module.Makerspace, "objects", manager)
    monkeypatch.setattr(module, "scoped_ids", lambda *_: [1])
    monkeypatch.setattr(module, "source_q", lambda *_: module.Q())
    monkeypatch.setattr(module.ToBuyItem, "objects", MagicMock())
    monkeypatch.setattr(module, "apply_range", lambda rows, *_: rows)
    monkeypatch.setattr(module, "with_purchase_totals", lambda _: MagicMock())
    monkeypatch.setattr(module, "period_expression", lambda field, grain, **kwargs: seen.update(kwargs))
    try:
        module.build_procurement_performance(1)
    except TypeError:  # the mocked rows stop the builder after the query is described
        pass
    assert seen == {"makerspace": space}


def test_two_first_saves_of_event_money_settings_are_serialised(monkeypatch):
    from apps.payments import views_event_money as module

    taken = {}

    class Locked(Exception):
        pass

    def lock(ids, **kwargs):
        taken.update(kwargs)
        raise Locked

    monkeypatch.setattr(module, "lock_makerspaces", lock)
    monkeypatch.setattr(module, "require_space_wide", lambda *_: None)
    monkeypatch.setattr(module, "EventMoneySettingsInput", MagicMock())
    view = SimpleNamespace(_space=lambda request, pk: _space("UTC"))
    with pytest.raises(Locked):
        module.EventMoneySettingsView.patch.__wrapped__(view, SimpleNamespace(user=None, data={}), 1)
    assert taken == {"role": "write", "serialize": True}


def test_category_edit_reads_the_row_again_under_its_lock(monkeypatch):
    from apps.admin_api import views_categories as module

    order = []
    monkeypatch.setattr(module, "lock_makerspaces", lambda *a, **k: order.append("space"))
    monkeypatch.setattr(module, "require_action", lambda *_: None)
    monkeypatch.setattr(module, "get_object_or_404", lambda *a, **k: order.append("row"))
    monkeypatch.setattr(module.Category, "objects", MagicMock())
    monkeypatch.setattr(module.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(module.audit, "record", lambda *a, **k: None)
    instance = SimpleNamespace(pk=3, makerspace_id=1, makerspace=None,
                               refresh_from_db=lambda: order.append("reread"))
    serializer = SimpleNamespace(instance=instance, save=lambda: order.append("save") or instance)
    view = SimpleNamespace(request=SimpleNamespace(user=None))
    module.CategoryDetailView.perform_update.__wrapped__(view, serializer)
    assert order == ["space", "row", "reread", "save"]


def test_offline_snapshot_reads_the_clock_after_the_lock(monkeypatch):
    from apps.devices import services_adapter_offline as module

    clock = [datetime(2026, 12, 26, 10, 0, tzinfo=UTC)]

    class Waited:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            clock[0] += timedelta(seconds=30)  # another request held the lock meanwhile
            return SimpleNamespace(makerspace=None)

        def __exit__(self, *_):
            return False

    cache = MagicMock()
    monkeypatch.setattr(module.timezone, "now", lambda: clock[0])
    monkeypatch.setattr(module, "signed_read_admission", Waited)
    monkeypatch.setattr(module, "locked_report_binding", lambda *a, **k: SimpleNamespace(pk=1, makerspace_id=1))
    monkeypatch.setattr(module, "allowed_entries", lambda *_: {})
    monkeypatch.setattr(module, "ttl_seconds", lambda _: 900)
    monkeypatch.setattr(module.AdapterAccessCache, "objects", cache)
    monkeypatch.setattr(module, "audit_adapter", lambda *a, **k: None)
    monkeypatch.setattr(module, "current_kid", lambda: "k")
    monkeypatch.setattr(module, "sign", lambda _: ("k", "s"))
    assert module.build(None, 1)["version"] == int(clock[0].timestamp())
    assert cache.update_or_create.call_args.kwargs["defaults"]["issued_at"] == clock[0]
