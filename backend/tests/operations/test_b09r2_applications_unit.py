"""backend-B09-r2 F6, database-free: staff application routes and the hub keep to the reader's unit."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from rest_framework.exceptions import NotFound

from apps.events.hackathons import application_scope, views_decisions, views_review
from apps.operations.requests_hub import sources_programme

EVENT = SimpleNamespace(pk=1, makerspace_id=4)
REQUEST = SimpleNamespace(user=SimpleNamespace(pk=7))


class Stop(Exception):
    pass


class ApplicationScopeTests(SimpleTestCase):
    def test_an_out_of_unit_subject_reads_as_missing(self):
        with patch.object(application_scope.unit_scope, "allowed_ids", return_value={5}), \
                patch.object(application_scope.HackathonApplication, "objects") as objects:
            objects.filter.return_value.filter.return_value.exclude.return_value.exists.return_value = True
            with self.assertRaises(NotFound):
                application_scope.require_subjects(REQUEST.user, EVENT, [{"application_id": 2}])
        with patch.object(application_scope.unit_scope, "allowed_ids", return_value=None):
            application_scope.require_subjects(REQUEST.user, EVENT, [{"application_id": 2}])

    def test_staff_commands_check_the_unit_before_they_act(self):
        cases = ((views_decisions.ExtendRsvpView, views_decisions, "require_applications", {"application_id": 2}),
                 (views_decisions.StaffRsvpView, views_decisions, "require_applications", {"application_id": 2}),
                 (views_decisions.DecisionStageView, views_decisions, "require_subjects", {}),
                 (views_decisions.DecisionReleaseView, views_decisions, "require_batch", {}),
                 (views_review.ReviewAssignView, views_review, "require_subjects", {}))
        for view_class, module, check, kwargs in cases:
            view = view_class()
            view.admin_target = lambda *args: (EVENT, None)
            view.command_data = lambda *args: {"decisions": [], "subjects": [], "batch_id": 3}
            with self.subTest(view=view_class.__name__), patch.object(module, check, side_effect=Stop):
                with self.assertRaises(Stop):
                    view.post(REQUEST, pk=1, **kwargs)

    def test_the_hub_narrows_applications(self):
        rows = MagicMock()
        with patch("apps.events.hackathons.application_scope.narrow_applications", return_value=rows) as narrow, \
                patch("apps.events.hackathons.admission_models.HackathonApplication.objects"), \
                patch.object(sources_programme, "_managed_events"):
            sources_programme._applications(REQUEST.user, SimpleNamespace(pk=4), None)
        self.assertEqual(narrow.call_args.args[1:], (REQUEST.user, 4))
