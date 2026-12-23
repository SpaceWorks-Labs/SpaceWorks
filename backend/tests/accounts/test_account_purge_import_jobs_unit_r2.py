"""line-operations-02-r2 F3, database-free: the object is deleted before the reference is cleared."""
from unittest.mock import MagicMock, patch

import pytest

from apps.accounts import account_purge_scrub as scrub


def _jobs(*jobs):
    rows = MagicMock()
    rows.filter.return_value.select_for_update.return_value.order_by.return_value = list(jobs)
    return rows


def _job(upload):
    job = MagicMock()
    job.upload, job.rows = upload, [{"name": "Drill"}]
    return job


def test_object_is_deleted_before_the_reference_is_cleared():
    calls = []
    job = _job("bulk-imports/a.csv")
    job.save.side_effect = lambda **kwargs: calls.append(("save", job.upload, job.rows))
    with patch.object(scrub, "_rows", return_value=_jobs(job)), \
            patch("apps.admin_api.tasks._delete_import_upload",
                  side_effect=lambda upload: calls.append(("delete", upload))), \
            patch("apps.audit.services.record") as record, \
            patch("apps.makerspaces.models.Makerspace.objects") as spaces:
        scrub._import_jobs(MagicMock(), 7)
    assert calls == [("delete", "bulk-imports/a.csv"), ("save", "", [])]
    job.save.assert_called_once_with(update_fields=["upload", "rows", "updated_at"])
    assert record.call_args.args[1] == "bulk_import.payload_erased"
    assert record.call_args.kwargs["meta"] == {"count": 1}
    spaces.get.assert_called_once_with(pk=7)


def test_storage_failure_raises_and_leaves_the_reference():
    job = _job("bulk-imports/b.csv")
    with patch.object(scrub, "_rows", return_value=_jobs(job)), \
            patch("apps.admin_api.tasks._delete_import_upload", side_effect=OSError("storage down")), \
            pytest.raises(OSError):
        scrub._import_jobs(MagicMock(), 7)
    assert job.upload == "bulk-imports/b.csv" and job.rows == [{"name": "Drill"}]
    job.save.assert_not_called()


def test_rows_only_job_needs_no_storage_call():
    job = _job("")
    with patch.object(scrub, "_rows", return_value=_jobs(job)), \
            patch("apps.admin_api.tasks._delete_import_upload") as delete, \
            patch("apps.audit.services.record"), patch("apps.makerspaces.models.Makerspace.objects"):
        scrub._import_jobs(MagicMock(), 7)
    delete.assert_not_called()
    assert job.rows == []
