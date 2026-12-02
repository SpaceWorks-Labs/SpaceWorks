"""REVIEW-DEEPUX: demonstrate real defects found in the uncommitted FIX-923 / DEEP-UX-1 product code."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.data_export import services
from apps.data_export.models import DataExportJob
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def test_dispatch_failure_path_can_fail_a_pending_job(monkeypatch):
    """tenant_migration/views_admission_export.py:159 calls _fail_job on a job that was just created PENDING
    (the worker never claimed it). It must end FAILED, as it did before the status=RUNNING compare-and-set."""
    monkeypatch.setattr(services.storage, "delete_object", lambda key: None)
    from apps.accounts.models import User
    space = card_space(f"rdux-export-{uuid4().hex[:6]}")
    actor = User.objects.create_user(username=f"u{uuid4().hex[:8]}", password="x" * 14)
    job = DataExportJob.objects.create(
        makerspace=space, requested_by=actor, fidelity="REDACTED", status=DataExportJob.Status.PENDING,
        object_key=f"data-exports/{space.pk}/{uuid4().hex}.zip", expires_at=timezone.now() + timedelta(days=1))
    services._fail_job(job, DataExportJob.FailureCode.INTERNAL_ERROR, "The migration export worker is unavailable.")
    job.refresh_from_db()
    assert job.status == DataExportJob.Status.FAILED


@pytest.mark.parametrize("raw", ["\u00b2", "\u00b3"])
def test_queue_filter_product_param_rejects_unicode_superscript_digits_with_400(raw):
    """str.isdigit() is True for superscripts but int() raises ValueError -> HTTP 500 instead of a 400."""
    from apps.hardware_requests.queue_filters import _positive_int
    with pytest.raises(ValidationError):
        _positive_int({"product": raw}, "product")
