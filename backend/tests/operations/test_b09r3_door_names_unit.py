"""backend-B09-r3 F4, database-free: door check-in and card scan mask the name without a personal-data window."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.events import id_cards_views

EVENT = SimpleNamespace(makerspace_id=4)


class DoorNameTests(SimpleTestCase):
    def _scan(self, visible):
        row = SimpleNamespace(pk=1, name="Asha Rao", status="registered")
        request = SimpleNamespace(user=SimpleNamespace(pk=7), data={"payload": "x"})
        with patch("apps.events.event_authority.get_event", return_value=EVENT), \
                patch("apps.events.services_checkin_cards.candidates", return_value=[row]), \
                patch("apps.accounts.pii_presentation.pii_visible", return_value=visible):
            return id_cards_views.EventCardScanView().post(request, 1).data["registrations"][0]["name"]

    def test_a_card_scan_masks_the_name_without_a_window(self):
        self.assertNotEqual(self._scan(False), "Asha Rao")

    def test_the_desk_keeps_the_name(self):
        self.assertEqual(self._scan(True), "Asha Rao")
