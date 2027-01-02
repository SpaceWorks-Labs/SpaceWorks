"""A ticket in the price-drop list reads on the clock of its event (screens-01a L1). Database-free."""
from decimal import Decimal
from types import SimpleNamespace as Row
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.payments.price_drop import find_tickets
from tests.payments.test_price_drop_zone_01a import PAYMENT, SPACE, START


class PriceDropTicketZoneTests(SimpleTestCase):
    def test_a_ticket_reads_on_the_clock_of_its_event(self):
        event = Row(title="Class", starts_at=START, timezone_name="Europe/Lisbon", makerspace=SPACE)
        charge = Row(payment=PAYMENT, left=Decimal(30), unsure=Decimal(0))
        with patch.object(find_tickets, "available", return_value=Decimal(30)):
            found = find_tickets._offers(event, Row(pk=9), [charge], baseline=Decimal(30), after=Decimal(20),
                                         owed=Decimal(10), used={})
        self.assertEqual(found[0].as_json()["timezone"], "Europe/Lisbon")
