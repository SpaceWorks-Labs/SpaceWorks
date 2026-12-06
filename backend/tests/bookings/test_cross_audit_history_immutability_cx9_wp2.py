"""Arrival, departure, frozen price and audit survive raw mutation attempts."""
from datetime import timedelta

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.bookings.models_arrival import BookingCheckInEvent
from apps.bookings.models_departure import BookingDepartureEvent, BookingIssue
from apps.bookings.services_arrival import confirm_arrival, qr_value
from apps.bookings.services_departure import record_departure
from apps.payments.models import Payment
from tests.bookings.route_support_cx11b_g1 import Route, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]


@pytest.mark.parametrize("kind,verb", [(kind, verb) for kind in ("arrival", "departure", "price", "audit")
    for verb in ("UPDATE", "DELETE") if (kind, verb) != ("price", "DELETE")])
def test_booking_evidence_and_price_are_database_protected(kind, verb):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL immutability triggers")
    w = world(Route("admin-booking-arrival-confirm"), False)
    now = timezone.now()
    Booking.objects.filter(pk=w.booking.pk).update(starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(minutes=55))
    w.booking.refresh_from_db()
    confirm_arrival(w.room, qr_value(w.booking), actor=w.actor)
    record_departure(w.booking, actor=w.actor, outcome="damaged", remark="Keep this history")
    choices = {"arrival": (BookingCheckInEvent, BookingCheckInEvent.objects.get(booking=w.booking).pk, "action", "reversed"),
        "departure": (BookingDepartureEvent, BookingDepartureEvent.objects.get(booking=w.booking).pk, "outcome", "all_good"),
        "price": (Booking, w.booking.pk, "pricing_snapshot", '{"total": "0"}'),
        "audit": (AuditLog, AuditLog.objects.get(makerspace=w.tenant, action="booking.arrival_confirmed").pk, "action", "forged")}
    models = (Booking, BookingCheckInEvent, BookingDepartureEvent, BookingIssue, Payment, AuditLog)
    before = [list(model.objects.order_by("pk").values()) for model in models]
    model, pk, field, value = choices[kind]
    table = model._meta.db_table
    sql, params = f'DELETE FROM "{table}" WHERE id = %s', [pk]
    if verb == "UPDATE":
        sql, params = f'UPDATE "{table}" SET "{field}" = %s WHERE id = %s', [value, pk]
    with pytest.raises(DatabaseError) as caught, transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
    cause = caught.value.__cause__
    assert getattr(cause, "sqlstate", getattr(cause, "pgcode", None)) == "P0001"
    assert [list(model.objects.order_by("pk").values()) for model in models] == before
    assert list(AuditLog.objects.filter(makerspace=w.tenant, action__startswith="booking.").order_by("pk").values_list("action", flat=True)) == [
        "booking.arrival_confirmed", "booking.departure_recorded"]
