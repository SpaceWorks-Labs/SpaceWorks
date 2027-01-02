"""backend-B09-r2 F2: free-text answers are personal data, so their exports need the PII window."""
from django.test import SimpleTestCase

from apps.operations.report_registry import REPORT_REGISTRY


class AnswerExportTests(SimpleTestCase):
    def test_every_report_that_emits_answers_is_identity_bearing(self):
        emitting = {key for key, definition in REPORT_REGISTRY.items()
                    if any("answers" in field for field in definition.fields)}
        self.assertGreaterEqual(emitting, {"booking-answers", "event-feedback", "event-registrations"})
        self.assertEqual({key for key in emitting if not REPORT_REGISTRY[key].identity_bearing}, set())
