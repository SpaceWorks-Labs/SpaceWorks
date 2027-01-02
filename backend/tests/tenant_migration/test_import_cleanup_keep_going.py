"""One expired import that cannot be finished never holds up the others, and nothing of it is half done."""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.operations.models import PeriodicTaskRun
from apps.operations.sweep_isolation import collect
from apps.tenant_migration import import_job_cleanup as cleanup
from apps.tenant_migration.models import TenantImportJob
from apps.tenant_migration.services_import_staging import staging_lease_name

pytestmark = pytest.mark.django_db(transaction=True)
Status = TenantImportJob.Status


@pytest.fixture(autouse=True)
def _first_turn():
    cache.clear()


def _expired(tmp_path, number, hours, **values):
    archive = tmp_path / f"{number}.age"
    archive.write_bytes(b"encrypted")
    job = TenantImportJob.objects.create(
        source_archive_digest=str(number) * 64, archive_path=str(archive),
        expires_at=timezone.now() - timedelta(hours=hours), **values)
    PeriodicTaskRun.objects.create(name=staging_lease_name(job.pk), last_run_at=timezone.now())
    return job, archive


def _run(**options):
    PeriodicTaskRun.objects.filter(name=cleanup.CLEANUP_LEASE_NAME).delete()
    with collect() as failures:
        return cleanup.cleanup_expired_import_jobs(**options), failures.summary


def _lease(job):
    return PeriodicTaskRun.objects.filter(name=staging_lease_name(job.pk)).exists()


def _break(monkeypatch, broken):
    """The row of this job cannot be deleted. Its lease is removed just before, in the same transaction."""
    delete = TenantImportJob.delete

    def refuse(self, *args, **kwargs):
        if self.pk == broken.pk:
            assert not _lease(self)
            raise RuntimeError("no")
        return delete(self, *args, **kwargs)
    monkeypatch.setattr(TenantImportJob, "delete", refuse)


def test_a_job_that_fails_keeps_everything_and_the_others_are_finished(tmp_path, monkeypatch):
    space = Makerspace.objects.create(name="Imported", slug="cleanup-imported")
    first, first_file = _expired(tmp_path, 1, 3, status=Status.READY)
    broken, broken_file = _expired(tmp_path, 2, 2, status=Status.READY)
    done, done_file = _expired(tmp_path, 3, 1, status=Status.COMPLETED, target_makerspace=space)
    with monkeypatch.context() as patch:
        _break(patch, broken)
        assert _run() == (2, "failed=1 job=import_job_expiry first_error=RuntimeError")
    assert not TenantImportJob.objects.filter(pk=first.pk).exists() and not _lease(first)
    done.refresh_from_db()
    assert done.archive_path == "" and not first_file.exists() and not done_file.exists()
    assert TenantImportJob.objects.filter(pk=broken.pk).exists() and _lease(broken) and broken_file.exists()

    # The next run finishes only what was left.
    assert _run() == (1, "")
    assert not TenantImportJob.objects.filter(pk=broken.pk).exists()
    assert not _lease(broken) and not broken_file.exists()


def test_a_job_that_fails_on_every_run_does_not_fill_the_batch(tmp_path, monkeypatch):
    jobs = [_expired(tmp_path, number, 5 - number, status=Status.READY)[0] for number in (1, 2, 3)]
    _break(monkeypatch, jobs[0])  # the one that expired first
    assert sum(_run(batch_size=1)[0] for _ in range(3)) == 2
    assert list(TenantImportJob.objects.values_list("pk", flat=True)) == [jobs[0].pk]
