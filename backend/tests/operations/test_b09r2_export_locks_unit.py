"""backend-B09-r2 F4, database-free: a report export builds and uploads with no row locked."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.operations import report_export_jobs as jobs


class ExportLockTests(SimpleTestCase):
    def _run(self, *, still_queued):
        order = []
        job = MagicMock(failure_code="", object_key="reports/x.csv")
        queued = MagicMock()
        queued.filter.return_value.first.return_value = job
        queued.select_for_update.side_effect = lambda **kwargs: (order.append("job-lock"), queued)[1]
        queued.filter.return_value.exists.return_value = still_queued
        manager = MagicMock()
        manager.filter.return_value = queued
        # The old code locked through this chain before it built the file.
        manager.select_for_update.side_effect = lambda **kwargs: (order.append("job-lock"), manager)[1]
        with patch.object(jobs.ReportExportJob, "objects", manager), \
                patch.object(jobs, "_claim_export", return_value=True, create=True), \
                patch.object(jobs, "lock_makerspaces", side_effect=lambda *a, **k: order.append("space-lock"), autospec=True), \
                patch.object(jobs, "transaction"), patch.object(jobs, "record"), \
                patch.object(jobs, "ReportFileCleanup", create=True) as cleanup, \
                patch.object(jobs, "_render", side_effect=lambda row: order.append("render") or 5):
            jobs._run_locked_export("job", 4)
        return order, job, cleanup

    def test_the_file_is_built_before_any_row_is_locked(self):
        order, job, cleanup = self._run(still_queued=True)
        self.assertEqual(order, ["render", "space-lock", "job-lock"])
        self.assertEqual(job.status, "ready")
        cleanup.objects.filter.assert_not_called()

    def test_an_upload_for_a_job_that_went_away_is_queued_for_deletion(self):
        _, job, cleanup = self._run(still_queued=False)
        cleanup.objects.filter.assert_called_once_with(object_key="reports/x.csv")
        job.save.assert_not_called()
