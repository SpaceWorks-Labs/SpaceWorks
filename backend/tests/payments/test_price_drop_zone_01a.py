"""The price-drop list names the clock a start is read on: the event's own, else the space's (screens-01a L1).
Database-free."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as Row
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.bookings.models import Booking
from apps.payments.price_drop import find_bookings, find_membership

START = datetime(2027, 7, 15, 12, tzinfo=timezone.utc)
SPACE = Row(pk=3, timezone="Asia/Kolkata")
PAYMENT = Row(pk=4, currency="usd", amount=Decimal(30), pricing_snapshot={})
SHARE = (Decimal(30), Decimal(10))


class PriceDropZoneTests(SimpleTestCase):
    def assert_zone(self, found, zone):
        row = found.as_json()
        self.assertEqual((row["starts_at"], row["timezone"]), (START.isoformat(), zone))

    def test_a_membership_reads_on_the_clock_of_its_space(self):
        with patch.object(find_membership, "by_total", return_value=SHARE), \
                patch.object(find_membership, "_entered", return_value=None):
            found = find_membership._affected(Row(pk=2, name="Maker", makerspace=SPACE), PAYMENT, 30, 20, START, 5)
        self.assert_zone(found, "Asia/Kolkata")

    def test_a_booking_reads_on_the_clock_of_its_space(self):
        booking = Row(pk=12, starts_at=START, space=Row(name="Laser room", makerspace=SPACE))
        with patch.object(Booking, "objects") as rows, \
                patch.object(find_bookings, "settled_payments", return_value={12: PAYMENT}), \
                patch("apps.bookings.service_payments.booking_quote",
                      return_value=Row(currency="usd", total=Decimal(20))), \
                patch.object(find_bookings, "by_total", return_value=SHARE):
            rows.filter.return_value.select_related.return_value.order_by.return_value = [booking]
            found = find_bookings.find_bookings(SPACE)
        self.assert_zone(found[0], "Asia/Kolkata")
