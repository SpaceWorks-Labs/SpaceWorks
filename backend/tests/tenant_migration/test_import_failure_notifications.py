"""Only a fenced failed import emits an operator notice; retries share the incident."""
from datetime import timedelta
from uuid import uuid4
import pytest
from django.utils import timezone
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models_email import EmailLog
from apps.tenant_migration.models_import_job import TenantImportJob
from apps.tenant_migration.services_import_run import _record_failure

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenant_migration]


def test_fenced_import_failure_is_operator_only_once_and_stale_attempt_is_silent(monkeypatch):
    root = User.objects.create_superuser("import-notice-root", email="import-root@example.test", role="superadmin",
        email_verified_at=timezone.now())
    token = uuid4()
    job = TenantImportJob.objects.create(status="materializing", source_archive_digest="a" * 64,
        run_attempt=token, expires_at=timezone.now() + timedelta(days=1))
    monkeypatch.setattr("apps.tenant_migration.object_import.rollback_import_objects", lambda row: None)
    _record_failure(job, RuntimeError("private/object/key"), attempt=uuid4())
    job.refresh_from_db()
    assert job.status == "materializing"
    assert EmailLog.objects.filter(source_kind="operations.attention").count() == 0
    _record_failure(job, RuntimeError("private/object/key"), attempt=token)
    _record_failure(job, RuntimeError("private/object/key"), attempt=token)
    job.refresh_from_db()
    assert (job.status, job.failure_code) == ("failed", "materialization_failed")
    assert list(EmailLog.objects.filter(source_kind="operations.attention").values_list("recipient_id", "event")) == [(root.pk, "tenant_import_failed")]
    assert AuditLog.objects.filter(action="operations.failure_alerted").count() == 1
    assert "private/object/key" not in repr(AuditLog.objects.get(action="operations.failure_alerted").meta)
