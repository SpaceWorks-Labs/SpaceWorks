"""FIX-906 (D03 round 9): a failed export outcome only lands on a job that is still RUNNING."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.data_export import services
from apps.data_export.models import DataExportJob
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _job(status):
    from apps.accounts.models import User
    space = card_space(f"fix906-export-{uuid4().hex[:6]}")
    actor = User.objects.create_user(username=f"u{uuid4().hex[:8]}", password="x" * 14)
    return DataExportJob.objects.create(
        makerspace=space, requested_by=actor, fidelity="REDACTED", status=status,
        object_key=f"data-exports/{space.pk}/{uuid4().hex}.zip", expires_at=timezone.now() + timedelta(days=1))


def test_fail_job_does_not_overwrite_a_job_that_finished_meanwhile(monkeypatch):
    monkeypatch.setattr(services.storage, "delete_object", lambda key: None)
    job = _job(DataExportJob.Status.AVAILABLE)
    services._fail_job(job, DataExportJob.FailureCode.INTERNAL_ERROR, "boom")
    job.refresh_from_db()
    assert job.status == DataExportJob.Status.AVAILABLE and job.failure_code == ""


def test_fail_job_fails_a_running_job(monkeypatch):
    monkeypatch.setattr(services.storage, "delete_object", lambda key: None)
    job = _job(DataExportJob.Status.RUNNING)
    services._fail_job(job, DataExportJob.FailureCode.INTERNAL_ERROR, "boom")
    job.refresh_from_db()
    assert job.status == DataExportJob.Status.FAILED and job.failure_code == DataExportJob.FailureCode.INTERNAL_ERROR
