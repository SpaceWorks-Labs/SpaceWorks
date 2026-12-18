"""Exact HTTP duration/notice/advance and DST opening-hour boundaries."""
from datetime import datetime, timedelta, timezone as utc

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace, Booking
from apps.payments.models import Payment
from tests.bookings.route_support_cx11b_g1 import Route, world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]


def state():
    return [list(model.objects.order_by("pk").values()) for model in (Booking, Payment, AuditLog)]


def configured(native, monkeypatch):
    w = world(Route("admin-space-booking-list"), native)
    w.now = timezone.now().replace(microsecond=0)
    monkeypatch.setattr(timezone, "now", lambda: w.now)
    BookableSpace.objects.filter(pk=w.room.pk).update(min_booking_duration_minutes=30,
        max_booking_duration_minutes=480, booking_lead_time_minutes=60, max_booking_advance_days=30)
    return w


def send(w, start, end):
    return command(w.client, w.route.name, "post", [w.room.pk], {
        "member_id": w.member.pk, "starts_at": start.isoformat(), "ends_at": end.isoformat()})


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("rule", ["minimum", "maximum", "lead", "advance"])
@pytest.mark.parametrize("outside", [False, True], ids=["exact-boundary", "one-microsecond-outside"])
def test_http_booking_rules_include_exact_endpoints_and_refuse_next_without_write(native, rule, outside, monkeypatch):
    w = configured(native, monkeypatch)
    start = w.now + timedelta(days=2)
    end = start + timedelta(hours=1)
    delta = timedelta(microseconds=int(outside))
    if rule == "minimum":
        end = start + timedelta(minutes=30) - delta
    elif rule == "maximum":
        end = start + timedelta(minutes=480) + delta
    elif rule == "lead":
        start = w.now + timedelta(minutes=60) - delta
        end = start + timedelta(hours=1)
    else:
        start = w.now + timedelta(days=30) + delta
        end = start + timedelta(hours=1)
    before = state()
    if outside:
        with no_domain_writes():
            response = send(w, start, end)
        field = "ends_at" if rule in {"minimum", "maximum"} else "starts_at"
        assert response.status_code == 400
        assert set(response.data) == {field}
        assert response.data[field].code == "invalid"
        assert state() == before
    else:
        response = send(w, start, end)
        assert response_pair(response) == (201, None), response.data
        row = Booking.objects.get(pk=response.data["id"])
        assert (row.starts_at, row.ends_at, row.status, row.member_id) == (start, end, "confirmed", w.member.pk)
        assert AuditLog.objects.filter(makerspace=w.tenant, action="booking.created").count() == 1
        assert Payment.objects.filter(makerspace=w.tenant).count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("date,hour,minutes", [("2030-03-10", 6, 120), ("2030-11-03", 5, 240)])
@pytest.mark.parametrize("outside", [False, True], ids=["closing", "after-closing"])
def test_both_dst_changes_use_the_tenant_opening_interval_in_elapsed_time(native, date, hour, minutes, outside, monkeypatch):
    w = world(Route("admin-space-booking-list"), native)
    start = datetime.fromisoformat(date).replace(hour=hour, tzinfo=utc.utc)
    # Keep token, MFA and presence clocks real; only booking admission's
    # injected `now` belongs to this future DST window.
    class AdmissionClock:
        def now(self):
            return start - timedelta(days=1)

        def __getattr__(self, name):
            return getattr(timezone, name)

    monkeypatch.setattr("apps.bookings.services_bookings.timezone", AdmissionClock())
    w.tenant.timezone = "America/New_York"
    w.tenant.opening_hours = {"weekly": {}, "exceptions": {date: [{"start": "01:00", "end": "04:00"}]}}
    w.tenant.save(update_fields=["timezone", "opening_hours"])
    end = start + timedelta(minutes=minutes, microseconds=int(outside))
    before = state()
    response = send(w, start, end)
    if outside:
        assert response.status_code == 400
        assert set(response.data) == {"starts_at"}
        assert response.data["starts_at"].code == "invalid"
        assert state() == before
    else:
        assert response_pair(response) == (201, None), response.data
        row = Booking.objects.get(pk=response.data["id"])
        assert (row.starts_at, row.ends_at, row.status) == (start, end, "confirmed")
        assert (row.ends_at - row.starts_at).total_seconds() == minutes * 60
        assert AuditLog.objects.filter(makerspace=w.tenant, action="booking.created").count() == 1
        assert Payment.objects.filter(makerspace=w.tenant).count() == 0
