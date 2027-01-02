"""Which imports a cleanup may still roll back once it holds their lock, without a database."""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from django.utils import timezone

from apps.tenant_migration import import_rollback, services_import_run

NOW = timezone.now()


def _job(status, space=None, *, expired=False):
    return SimpleNamespace(
        pk=uuid.uuid4(), status=status, expires_at=NOW + timedelta(hours=-1 if expired else 1),
        target_makerspace=space and SimpleNamespace(lifecycle_state=space))


@pytest.fixture
def held(monkeypatch):
    """``held(job, acquired)`` runs one cleanup and says what it did."""
    def run(job, acquired=True):
        rollback, jobs = Mock(), Mock()
        jobs.objects.select_related.return_value.filter.return_value.first.return_value = job
        jobs.Status = import_rollback.Status

        @contextmanager
        def lock(_job_id):
            yield SimpleNamespace(acquired=acquired)

        monkeypatch.setattr(import_rollback, "import_run_lock", lock)
        monkeypatch.setattr(import_rollback, "TenantImportJob", jobs)
        monkeypatch.setattr(import_rollback, "rollback_import_objects", rollback)
        done = import_rollback.rollback_dead_import(uuid.uuid4(), now=NOW)
        assert done == rollback.called
        return done
    return run


@pytest.mark.parametrize("job", [
    _job("failed"), _job("abandoned"), _job("failed", "importing"), _job("completed", "aborted", expired=True),
    _job("completed", "importing", expired=True),
])
def test_a_dead_import_is_rolled_back(held, job):
    assert held(job)


@pytest.mark.parametrize("job", [
    None, _job("finalizing", "importing"), _job("finalizing", "importing", expired=True),
    _job("completed", "importing"), _job("completed", "active", expired=True), _job("failed", "active"),
    _job("materializing", expired=True),
])
def test_an_import_that_came_back_keeps_its_files(held, job):
    assert not held(job)


def test_an_import_another_run_holds_is_skipped(held):
    assert not held(_job("failed", "importing"), acquired=False)


def test_a_failed_finalizing_run_rolls_back_only_under_the_lock(monkeypatch):
    job, guarded, direct = _job("finalizing", "importing"), Mock(), Mock()
    jobs = Mock()
    jobs.objects.filter.return_value.filter.return_value.update.return_value = 1
    jobs.objects.filter.return_value.filter.return_value.filter.return_value.update.return_value = 1
    monkeypatch.setattr(services_import_run, "TenantImportJob", jobs)
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.tenant_import", Mock())
    monkeypatch.setattr(import_rollback, "rollback_dead_import", guarded)
    monkeypatch.setattr("apps.tenant_migration.object_import.rollback_import_objects", direct)
    services_import_run._record_failure(job, ValueError("broken"), attempt=None)
    guarded.assert_called_once_with(job.pk)
    assert not direct.called
    # A materializing run holds the lock already; asking again on another connection would refuse.
    services_import_run._record_failure(job, ValueError("broken"), attempt=uuid.uuid4())
    assert direct.call_count == 1 and guarded.call_count == 1
