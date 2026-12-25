"""The desk's scan asks for the check-in right before it reads anything (database-free)."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.events import views_badge_prints as views


class BadgeDeskScanRightTests(SimpleTestCase):
    def test_a_person_without_the_check_in_right_is_refused_before_the_code_is_read(self):
        actor = SimpleNamespace(is_authenticated=True, pk=7)
        request = APIRequestFactory().post("/", {"checkin_token": "x"}, format="json")
        force_authenticate(request, user=actor)
        with patch.object(views.EventBadgeDeskView, "throttle_classes", []), \
                patch.object(views, "organiser_event", side_effect=PermissionDenied()) as asked, \
                patch.object(views, "scanned_registration") as read:
            response = views.EventBadgeDeskView.as_view()(request, pk=3)

        self.assertEqual(response.status_code, 403)
        asked.assert_called_once_with(actor, 3, views.CHECK_IN)
        read.assert_not_called()
