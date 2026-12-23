"""backend-B09-r2 F8, database-free: registration and booking exports are narrowed, not refused."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.operations import reports_booking_exports, reports_event_exports
from apps.operations.report_registry import REPORT_REGISTRY

ACTOR = SimpleNamespace(pk=7)


class NarrowedExportTests(SimpleTestCase):
    def test_the_three_exports_are_declared_narrowed_and_get_the_reader(self):
        for key in ("booking-reservations", "booking-answers", "event-registrations"):
            self.assertEqual(REPORT_REGISTRY[key].scope_kind, "members", key)
            self.assertTrue(REPORT_REGISTRY[key].passes_actor, key)

    def test_registrations_are_narrowed_before_the_limit(self):
        narrowed = MagicMock()
        narrowed.__getitem__.return_value = []
        with patch.object(reports_event_exports.EventRegistration, "objects"), \
                patch.object(reports_event_exports.unit_scope, "narrow", return_value=narrowed) as narrow:
            reports_event_exports.build_registrations(4, subject_kind="event", subject_id=1, limit=10, actor=ACTOR)
        self.assertEqual(narrow.call_args.args[1:], (ACTOR, 4, "member_id"))
        narrowed.__getitem__.assert_called_once()

    def test_bookings_are_narrowed_before_ordering(self):
        narrowed = MagicMock()
        narrowed.order_by.return_value = []
        with patch.object(reports_booking_exports.Booking, "objects"), \
                patch.object(reports_booking_exports, "narrow_user_queryset", return_value=narrowed) as narrow:
            reports_booking_exports.build_answers(4, subject_kind="bookable_space", subject_id=1, actor=ACTOR)
        self.assertEqual(narrow.call_args.args[1:4], (ACTOR, 4, "member_id"))
