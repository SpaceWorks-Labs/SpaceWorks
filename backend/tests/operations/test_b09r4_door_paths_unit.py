"""backend-B09-r4 F1, database-free: no door path gives a name to a superadmin with no personal-data window."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied

from apps.events import views_badge_prints, views_badges, views_checkin_offline
from apps.events.credentials import resolution

EVENT = SimpleNamespace(pk=1, makerspace_id=4)
REQUEST = SimpleNamespace(user=SimpleNamespace(pk=7), query_params={}, data={})


def window(open_):
    """Patches the one visibility question, wherever it is asked."""
    return patch("apps.accounts.pii_presentation.pii_visible", return_value=open_)


class DoorPathTests(SimpleTestCase):
    def _signed_scan(self, open_):
        registration = SimpleNamespace(pk=1, member_id=5, name="Asha Rao", status="registered", ticket_type_id=None)
        with window(open_), patch.object(resolution.event_authority, "require"), \
                patch.object(resolution, "download_is_open", return_value=True), \
                patch.object(resolution, "token_digest", return_value="d"), \
                patch.object(resolution.EventRegistrationCredential, "objects") as credentials, \
                patch.object(resolution.EventCheckInEvent, "objects") as attendance, \
                patch.object(resolution, "require_eligible"), \
                patch.object(resolution, "host_waiver_state", return_value="not_required"):
            credentials.filter.return_value.select_related.return_value.first.return_value = SimpleNamespace(
                registration=registration, generation=1)
            attendance.filter.return_value.order_by.return_value.first.return_value = None
            return resolution.resolve(EVENT, "x", actor=REQUEST.user)["name"]

    def test_the_signed_scan_masks_the_name_and_the_desk_keeps_it(self):
        self.assertNotEqual(self._signed_scan(False), "Asha Rao")
        self.assertEqual(self._signed_scan(True), "Asha Rao")

    def test_the_badge_desk_masks_names_answers_and_photos(self):
        payload = {"badge": {"name": "Asha Rao", "email": "a@x.org", "answers": {"q": "vegan"}, "photo": "data:"},
                   "badges": [{"name": "Ravi", "answers": {}}]}
        with window(False), patch.object(views_badge_prints, "desk_event", return_value=EVENT), \
                patch.object(views_badge_prints.badge_desk, "desk_payload", return_value=payload):
            data = views_badge_prints.EventBadgeDeskView().get(REQUEST, 1).data
        for text in ("Asha Rao", "a@x.org", "vegan", "Ravi", "data:"):
            self.assertNotIn(text, str(data))

    def test_the_offline_roster_and_the_badge_pdf_are_refused(self):
        with window(False), patch.object(views_checkin_offline, "_manageable_event", return_value=EVENT), \
                patch.object(views_checkin_offline, "issue_roster") as roster, \
                patch.object(views_badges, "_manageable_event", return_value=EVENT), \
                patch.object(views_badges, "prepare_badges") as badges:
            for call in (lambda: views_checkin_offline.EventOfflineRosterView().get(REQUEST, 1),
                         lambda: views_badges.EventBadgePdfView().post(REQUEST, 1)):
                with self.assertRaises(PermissionDenied) as refused:
                    call()
                self.assertEqual(refused.exception.detail["code"], "pii_access_required")
        roster.assert_not_called()
        badges.assert_not_called()
