"""backend-B09-r2 F11, database-free: a unit-limited manager reaches no schedule wider than their own rights."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.http import Http404
from django.test import SimpleTestCase

from apps.operations import report_schedule_reach as reach, views_report_schedules as views
from apps.operations.report_registry import REPORT_REGISTRY

LIMITED = SimpleNamespace(pk=7)
OWNER = SimpleNamespace(pk=1)


def _schedule(key):
    return SimpleNamespace(pk=3, created_by=OWNER, created_by_id=OWNER.pk, makerspace_id=4, report_key=key,
                           makerspace=None)


def _ids(user, *args):
    return {5} if user is LIMITED else None


class ScheduleReachTests(SimpleTestCase):
    def test_a_limited_manager_does_not_reach_a_whole_space_file(self):
        with patch("apps.makerspaces.member_unit_scope.allowed_user_ids", side_effect=_ids):
            for key in ("payments-ledger", "audit-trail"):
                self.assertFalse(reach.manager_reaches(LIMITED, _schedule(key), REPORT_REGISTRY[key]), key)
            self.assertTrue(reach.manager_reaches(OWNER, _schedule("audit-trail"), REPORT_REGISTRY["audit-trail"]))

    def test_run_now_update_and_delete_answer_like_a_missing_schedule(self):
        rows = MagicMock()
        rows.filter.return_value.values_list.return_value.first.return_value = "audit-trail"
        with patch.object(views, "manageable", return_value=rows), patch.object(views.rbac, "scope_by_action"), \
                patch.object(views.ReportSchedule, "objects"), patch.object(views, "require_module"), \
                patch.object(views, "get_object_or_404", return_value=_schedule("audit-trail")), \
                patch("apps.makerspaces.member_unit_scope.allowed_user_ids", side_effect=_ids):
            with self.assertRaises(Http404):
                views._scoped_schedule(LIMITED, 3)
