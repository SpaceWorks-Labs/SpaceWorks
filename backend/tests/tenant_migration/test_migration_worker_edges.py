"""Undeleted dump files do not hide others; an import a worker took is not marked failed (backend-B08)."""
from datetime import timedelta
import uuid

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.tenant_migration import tenant_dump_cleanup
from apps.tenant_migration.import_dispatch import fail_undispatched_import
from apps.tenant_migration.models import TenantDumpCapture
from apps.tenant_migration.models_import_job import TenantImportJob
from apps.tenant_migration.source_gate_guards import validate_task_coverage
from tests.tenant_migration.source_gate_helpers import make_actor, make_space

Status = TenantImportJob.Status


def test_every_scheduled_task_declares_how_it_meets_a_frozen_space():
    validate_task_coverage()


@pytest.mark.django_db
def test_a_file_that_cannot_be_deleted_goes_to_the_back_of_the_queue(monkeypatch):
    space, actor = make_space("dump-cleanup"), make_actor()
    for index, key in enumerate(("stuck", "fine")):
        capture = TenantDumpCapture.objects.create(
            makerspace=space, requested_by=actor, source_deployment_identity={}, source_makerspace_id=space.pk,
            source_makerspace_slug=space.slug, tenant_recipients=[], status=TenantDumpCapture.Status.REFUSED,
            unpublished_object_key=key, source_encryption_mode=False)
        TenantDumpCapture.objects.filter(pk=capture.pk).update(
            updated_at=timezone.now() - timedelta(hours=5 - index))
    monkeypatch.setattr(tenant_dump_cleanup.storage, "delete_archive", lambda key: key != "stuck")
    assert tenant_dump_cleanup.cleanup_refused_tenant_dump_artifacts(limit=1) == 0
    assert tenant_dump_cleanup.cleanup_refused_tenant_dump_artifacts(limit=1) == 1
    assert list(TenantDumpCapture.objects.exclude(unpublished_object_key="").values_list(
        "unpublished_object_key", flat=True)) == ["stuck"]


@pytest.mark.django_db
@pytest.mark.parametrize("taken", [False, True])
def test_a_dispatch_error_fails_only_an_import_no_worker_took(taken):
    actor = make_actor()
    job = TenantImportJob.objects.create(
        source_archive_digest="d" * 64, source_makerspace_id="1", source_makerspace_slug="s",
        source_makerspace_name="S", source_deployment_id="source", status=Status.MATERIALIZING,
        expires_at=timezone.now() + timedelta(days=1), actor=actor)
    if taken:
        TenantImportJob.objects.filter(pk=job.pk).update(run_attempt=uuid.uuid4())
    assert fail_undispatched_import(job, actor) is not taken
    job.refresh_from_db()
    assert job.status == (Status.MATERIALIZING if taken else Status.FAILED)
    assert AuditLog.objects.filter(action="tenant_migration.import_run_refused").count() == (0 if taken else 1)
