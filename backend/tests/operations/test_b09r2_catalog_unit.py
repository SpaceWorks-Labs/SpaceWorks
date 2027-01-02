"""backend-B09-r2 F10, database-free: a refused report is neither offered as available nor as a widget."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.operations import dashboard_widgets, views_reports

SPACE = SimpleNamespace(pk=4, id=4)
USER = SimpleNamespace(pk=7)


def _limited():
    return patch("apps.operations.report_unit_scope.allowed_user_ids", return_value={5})


class RefusedReportTests(SimpleTestCase):
    def test_the_catalog_says_why_a_whole_space_report_is_unavailable(self):
        view = views_reports.ReportCatalogView()
        request = SimpleNamespace(user=USER)
        with _limited(), patch.object(views_reports, "_makerspace_for_catalog", return_value=SPACE), \
                patch.object(views_reports, "require_module"), patch.object(views_reports.rbac, "can",
                                                                          return_value=True), \
                patch("apps.payments.payout_session.full_session", return_value=True), \
                patch("apps.operations.area_identity.named_rows_allowed", return_value=True), \
                patch("apps.operations.report_sources.definition_live", return_value=True):
            results = view.get(request, makerspace_id=4).data["results"]
        entries = {row["key"]: row for row in results}
        self.assertFalse(entries["audit-trail"]["available"])
        self.assertIn("limited to one unit", entries["audit-trail"]["unavailable_reason"])
        self.assertTrue(entries["stock-health"]["available"])

    def test_widgets_drop_refused_reports(self):
        with patch.object(dashboard_widgets, "active_user", return_value=True), \
                patch.object(dashboard_widgets, "is_servable", return_value=True), \
                patch.object(dashboard_widgets.rbac, "is_handout_only", return_value=False), \
                patch.object(dashboard_widgets.rbac, "can", return_value=True), \
                patch.object(dashboard_widgets, "source_enabled", return_value=True), \
                patch.object(dashboard_widgets, "feature_enabled", return_value=True), \
                patch("apps.operations.area_identity.named_rows_allowed", return_value=True):
            with _limited():
                limited = {w.key for w in dashboard_widgets.visible_widgets(USER, SPACE)}
            with patch("apps.operations.report_unit_scope.allowed_user_ids", return_value=None):
                everyone = {w.key for w in dashboard_widgets.visible_widgets(USER, SPACE)}
        self.assertIn("event-funnel", everyone - limited)
        self.assertIn("stock-health", limited)
