"""What an archived space still holds expires like any other's, and never holds up the next space."""
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.integrations.models import EmailLog
from tests.closed_space_helpers import close
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def two():
    """An archived space whose rows come first, and a working one."""
    closed, open_ = make_space("closed-retention"), make_space("open-retention")
    close(closed, "archived")
    return closed, open_


def test_report_files_and_exports_are_deleted(two):
    from apps.operations.models_report_exports import ReportExportJob
    from apps.operations.models_report_schedules import ReportFileCleanup
    from apps.operations.report_delivery_retention import sweep_report_files
    from apps.operations.report_export_jobs import sweep_export_jobs
    now, gone = timezone.now(), []
    for space_id, space in ((two[0].pk, two[0]), (987654321, None), (two[1].pk, two[1])):
        key = f"reports/{space_id}/x.csv"
        ReportFileCleanup.objects.create(source_makerspace_id=space_id, object_key=key, next_attempt_at=now)
        if space:
            ReportExportJob.objects.create(makerspace=space, report_key="recently-added", object_key=key,
                                           status="ready", expires_at=now - timedelta(minutes=1))
    sweep_export_jobs(now)
    sweep_report_files(now, delete_object=lambda key: gone.append(key) or True)
    assert not ReportExportJob.objects.exists()
    # The space behind the middle file does not exist any more. Whatever happens to it, the others go on.
    assert {key for key in gone if "987654321" not in key} == {f"reports/{space.pk}/x.csv" for space in two}
    assert not ReportFileCleanup.objects.filter(source_makerspace_id__in=[space.pk for space in two]).exists()


def test_card_files_are_deleted(two, monkeypatch):
    from apps.card_designs import job_outputs, storage, tasks
    from apps.card_designs.models import CardJob
    deleted, past = [], timezone.now() - timedelta(days=30)
    monkeypatch.setattr(storage, "delete", deleted.append)
    monkeypatch.setattr(job_outputs, "delete", deleted.append)
    for space in two:
        CardJob.objects.create(makerspace=space, kind="zip", idempotency_key=str(uuid.uuid4()), state="succeeded",
                               finished_at=past, result_expires_at=past, result_key=f"r{space.pk}",
                               parts=[f"p{space.pk}"])
    tasks.purge_expired_card_job_results.run()
    assert sorted(deleted) == sorted(f"{kind}{space.pk}" for space in two for kind in "rp")
    assert not CardJob.objects.exclude(result_key="").exists() and not CardJob.objects.exclude(parts=[]).exists()


def test_a_stalled_photo_batch_is_closed_and_not_resumed(two, monkeypatch):
    from apps.card_designs import photo_batch_apply
    from apps.card_designs.models import CardPhotoBatch
    resumed = []
    monkeypatch.setattr(photo_batch_apply, "_resume", lambda pk: resumed.append(pk) or True)
    batches = [CardPhotoBatch.objects.create(makerspace=space, created_by=make_member(f"batch-{space.pk}", space),
                                             kind="member_card", state="applying", expires_at=timezone.now())
               for space in two]
    assert photo_batch_apply.expire_stalled() == 1
    batches[0].refresh_from_db()
    assert batches[0].state == "done" and resumed == [batches[1].pk]


def test_import_files_and_message_logs_expire(two):
    from apps.admin_api.models import BulkImportJob
    from apps.admin_api.tasks import purge_expired_import_payloads
    from apps.notifications.retention import run_notification_retention
    past = timezone.now() - timedelta(days=100)
    for space in two:
        BulkImportJob.objects.create(makerspace=space, actor=make_member(f"import-{space.pk}", space), mode="preview",
                                     status="completed", completed_at=past, rows=[{"name": "A"}])
        log = EmailLog.objects.create(makerspace=space, status="sent", event="x", text_body="",
                                      to_email="member@example.test", subject="Test")
        EmailLog.objects.filter(pk=log.pk).update(sent_at=past)
    with patch("apps.admin_api.tasks._delete_import_upload"):
        assert purge_expired_import_payloads()["purged"] == 2
    assert run_notification_retention(now=timezone.now(), limit=10)["deleted"] == 2
    assert not BulkImportJob.objects.exclude(rows=[]).exists() and not EmailLog.objects.exists()


def test_page_files_are_deleted(two, monkeypatch):
    from apps.makerspaces import website_assets
    from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup as Cleanup
    from apps.makerspaces.public_page_asset_cleanup import sweep
    deleted = []
    monkeypatch.setattr(website_assets, "delete_object", lambda key: deleted.append(key) or True)
    for number, space in enumerate(two):
        Cleanup.objects.create(owner_kind="makerspace", owner_id=space.pk, page_id=9, size_bytes=4,
                               object_key=f"pages/makerspaces/{space.pk}/9/a.webp", storage_accounted=False,
                               due_at=timezone.now() - timedelta(minutes=5 - number))
    counts = sweep()
    assert (counts["deleted"], counts["failed"]) == (2, 0)
    assert {key for key in deleted if not key.startswith("staging/")} == {
        f"pages/makerspaces/{space.pk}/9/a.webp" for space in two}
