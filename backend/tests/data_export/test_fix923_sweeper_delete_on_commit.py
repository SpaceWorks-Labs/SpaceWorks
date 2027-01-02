"""FIX-923: the deadline sweeper deletes the bucket object only after its transaction commits."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.db import transaction
from django.utils import timezone

from apps.data_export import services
from apps.data_export.models import DataExportJob
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _running():
    from apps.accounts.models import User
    space = card_space(f"fix923-{uuid4().hex[:6]}")
    actor = User.objects.create_user(username=f"u{uuid4().hex[:8]}", password="x" * 14)
    return DataExportJob.objects.create(makerspace=space, requested_by=actor, fidelity="REDACTED",
        status=DataExportJob.Status.RUNNING, object_key=f"data-exports/{space.pk}/{uuid4().hex}.zip",
        expires_at=timezone.now() + timedelta(days=1))


def test_delete_waits_for_commit(monkeypatch, django_capture_on_commit_callbacks):
    deleted = []
    monkeypatch.setattr(services.storage, "delete_object", deleted.append)
    job = _running()
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        with transaction.atomic():
            assert services._fail_job(job, "internal_error", "x", delete_on_commit=True)
        assert deleted == []
    for callback in callbacks:
        callback()
    assert deleted == [job.object_key]


def test_rolled_back_sweep_never_deletes(monkeypatch, django_capture_on_commit_callbacks):
    deleted = []
    monkeypatch.setattr(services.storage, "delete_object", deleted.append)
    job = _running()
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                services._fail_job(job, "internal_error", "x", delete_on_commit=True)
                raise RuntimeError("audit failed")
    assert deleted == []
