"""An event card of a public page carries the event's own zone, so the page need not guess (screens-01a L4).
Database-free."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Row
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.makerspaces import public_page_derived as derived
from apps.makerspaces.public_page_projected_serializers import EventCard

START = datetime(2027, 7, 15, 12, tzinfo=timezone.utc)
EVENT = Row(title="Class", starts_at=START, ends_at=START + timedelta(hours=2), timezone_name="Asia/Kolkata",
            makerspace=None, public_token="t1")


class Rows(list):
    def count(self):
        return len(self)


class EventCardZoneTests(SimpleTestCase):
    def setUp(self):
        def events(owner, *, period="upcoming", now=None):
            return Rows([EVENT] if period == "upcoming" else [])

        for target, value in (("apps.separability.registry.runtime_active", lambda key: True),
                              ("apps.makerspaces.editions.public_surface_available", lambda key: True),
                              ("apps.makerspaces.public_page_access.canonical_origin", lambda space: "https://forge.test"),
                              ("apps.organizations.public_catalog.public_events_for", events)):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def assert_card(self, card):
        self.assertEqual(card["timezone"], "Asia/Kolkata")
        self.assertEqual(set(EventCard(card).data), set(card))

    def test_the_upcoming_events_of_a_page(self):
        cards, count = derived.event_cards("organization", Row(slug="guild"))
        self.assertEqual(count, 1)
        self.assert_card(cards[0])

    def test_the_events_section_of_an_organization_page(self):
        section = derived.derived_payload("organization", Row(slug="guild"), "organization_events", {"title": "Events"})
        self.assert_card(section["upcoming"]["results"][0])
