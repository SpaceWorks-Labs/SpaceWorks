"""Durable backup failure notifies only platform operators and never leaks failure detail."""
import pytest
from django.utils import timezone
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup.models import BackupRun
from apps.backup.services_runs import _fail_run
from apps.integrations.models_email import EmailLog

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]


def test_backup_finalizer_emits_one_redacted_operator_intent():
    root = User.objects.create_superuser("backup-notice-root", email="backup-root@example.test", role="superadmin",
        email_verified_at=timezone.now())
    User.objects.create_user("backup-notice-outsider", email="outsider@example.test")
    run = BackupRun.objects.create(cohort_at=timezone.now(), flag_snapshot={})
    failed = _fail_run(run, "credential=private-storage-secret")
    assert failed.status == "failed"
    _fail_run(run, "duplicate failure")
    logs = EmailLog.objects.filter(source_kind="operations.attention")
    assert list(logs.values_list("recipient_id", "event", "makerspace_id")) == [(root.pk, "backup_failed", None)]
    assert AuditLog.objects.filter(action="operations.failure_opened").count() == 1
    assert "private-storage-secret" not in repr(list(AuditLog.objects.filter(action="operations.failure_alerted").values_list("meta", flat=True)))
