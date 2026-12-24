"""backend-B09-r3 F2, database-free: hackathon stage preview, apply, progress and counts keep to the reader's unit."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.events.hackathons import admission_stage_assign as assign

STAGE = SimpleNamespace(pk=2, event_id=1, event=SimpleNamespace(makerspace_id=4), assignment_strategy="balanced",
                        version=1, reviews_per_application=2)
ACTOR = SimpleNamespace(pk=7)


class StageUnitTests(SimpleTestCase):
    def test_the_candidates_of_a_limited_reader_are_narrowed(self):
        with patch.object(assign.HackathonApplication, "objects"), \
                patch("apps.events.unit_scope.narrow", return_value=[]) as narrow, \
                patch.object(assign.AdmissionStageEntry, "objects"), patch.object(assign, "stages_for", MagicMock()):
            self.assertEqual(assign.candidates(STAGE, ACTOR), [])
        self.assertEqual(narrow.call_args.args[1:], (ACTOR, 4, "member_id"))

    def test_preview_plans_over_the_readers_candidates_only(self):
        with patch.object(assign, "require_feature"), patch.object(assign, "candidates", return_value=[]) as rows, \
                patch.object(assign.AdmissionStageReviewer, "objects"), \
                patch.object(assign.AdmissionStageAssignment, "objects"):
            assign.preview(event=STAGE.event, stage=STAGE, seed="s", actor=ACTOR)
        rows.assert_called_once_with(STAGE, ACTOR)
