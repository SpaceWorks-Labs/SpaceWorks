"""A committed import survives a passing storage problem, and a failed one can be finished later."""
from contextlib import contextmanager
from datetime import timedelta

import pytest
from botocore.exceptions import EndpointConnectionError
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import import_job_cleanup, import_retry, import_staging, object_storage
from apps.tenant_migration.finalization_retry import MAX_FINALIZATION_ATTEMPTS, ImportFinalizationDeferred
from apps.tenant_migration.insertion_errors import ImportVerificationError
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.models import TenantImportJob, TenantImportObject
from apps.tenant_migration.selfhost_move_import import SelfHostImportError
from apps.tenant_migration.services_import_job import run_import_job
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import (  # noqa: F401
    encryption_key, memory_objects, prepare_source_objects, remove_source_object_footprint, write_object_bundle,
)
from tests.tenant_migration.protocol_helpers import superadmin

pytestmark = pytest.mark.django_db(transaction=True)
Status = TenantImportJob.Status


@contextmanager
def _case(name, buckets):
    with enabled_encryption():
        user = make_user(name)
        with portable_import_case(make_space(name), user, prepare_source=prepare_source_objects) as case:
            case.decide_walk_in(user)
            write_object_bundle(case.root)
            remove_source_object_footprint(case, buckets)
            yield case


def _offline(monkeypatch):
    """Storage that is unreachable until the returned callable restores it."""
    real = object_storage.copy_from_staging

    def refuse(*_args, **_kwargs):
        cause = EndpointConnectionError(endpoint_url="http://minio")
        raise object_storage.TenantObjectStorageError("unreachable") from cause

    monkeypatch.setattr(object_storage, "copy_from_staging", refuse)
    return lambda: monkeypatch.setattr(object_storage, "copy_from_staging", real)


def _expire_claims(job):
    job.import_objects.update(claimed_at=timezone.now() - timedelta(minutes=16))


def test_a_storage_outage_after_the_commit_leaves_the_import_resumable(memory_objects, monkeypatch):
    with _case("outage", memory_objects) as case:
        restore = _offline(monkeypatch)
        with pytest.raises(ImportFinalizationDeferred):
            materialize_tenant(case.root, case.job, case.carried)
        case.job.refresh_from_db()
        assert case.job.status == Status.FINALIZING
        assert case.job.finalization_attempts == 1
        assert not case.job.import_objects.filter(state__in=("failed", "rolled_back")).exists()

        actor = superadmin("outage")
        _expire_claims(case.job)
        assert run_import_job(case.job.pk, actor_id=actor.pk).status == Status.FINALIZING
        restore()
        _expire_claims(case.job)
        assert run_import_job(case.job.pk, actor_id=actor.pk).status == Status.COMPLETED


def test_the_attempts_run_out(memory_objects, monkeypatch):
    with _case("bounded", memory_objects) as case:
        _offline(monkeypatch)
        with pytest.raises(ImportFinalizationDeferred):
            materialize_tenant(case.root, case.job, case.carried)
        TenantImportJob.objects.filter(pk=case.job.pk).update(finalization_attempts=MAX_FINALIZATION_ATTEMPTS)
        _expire_claims(case.job)
        with pytest.raises(object_storage.TenantObjectStorageError):
            run_import_job(case.job.pk, actor_id=superadmin("bounded").pk)
        case.job.refresh_from_db()
        assert case.job.status == Status.FAILED


def _fail_integrity(case, monkeypatch):
    real = object_storage.digest_object
    monkeypatch.setattr(object_storage, "digest_object",
                        lambda kind, key: (0, "0" * 64) if not key.startswith("tenant-imports/") else real(kind, key))
    with pytest.raises(ImportVerificationError):
        materialize_tenant(case.root, case.job, case.carried)
    monkeypatch.setattr(object_storage, "digest_object", real)
    case.job.refresh_from_db()
    assert case.job.status == Status.FAILED


def _archive(case, monkeypatch, tmp_path):
    path = tmp_path / "move.tar.age"
    path.write_bytes(b"encrypted")
    digest = import_retry.sha256_file(path)
    TenantImportJob.objects.filter(pk=case.job.pk).update(source_archive_digest=digest)

    @contextmanager
    def opened(_path, **_kwargs):
        yield case.root, case.carried

    monkeypatch.setattr(import_staging, "decrypted_archive", opened)
    return path, digest


def test_a_failed_import_is_finished_from_the_same_archive(memory_objects, monkeypatch, tmp_path):
    with _case("retry", memory_objects) as case:
        _fail_integrity(case, monkeypatch)
        archive, digest = _archive(case, monkeypatch, tmp_path)
        TenantImportJob.objects.filter(pk=case.job.pk).update(run_request={"offline": True})
        spaces = Makerspace.objects.count()
        actor = superadmin("retry")
        with pytest.raises(SelfHostImportError) as wrong:
            import_retry.retry_import(actor, case.job.pk, archive, "f" * 64)
        assert wrong.value.code == "archive_mismatch"

        job = import_retry.retry_import(actor, case.job.pk, archive, digest)

        assert job.status == Status.COMPLETED and job.failure_code == ""
        assert job.target_makerspace.lifecycle_state == "active"
        assert set(job.import_objects.values_list("state", flat=True)) == {TenantImportObject.State.VERIFIED}
        assert Makerspace.objects.count() == spaces
        assert AuditLog.objects.filter(action="tenant_migration.import_run_requested", actor=actor).exists()


def test_a_console_import_stays_importing_for_its_paired_switch_over(memory_objects, monkeypatch, tmp_path):
    with _case("retry-paired", memory_objects) as case:
        _fail_integrity(case, monkeypatch)
        archive, digest = _archive(case, monkeypatch, tmp_path)
        job = import_retry.retry_import(superadmin("retry-paired"), case.job.pk, archive, digest)
        assert job.status == Status.COMPLETED
        assert job.target_makerspace.lifecycle_state == "importing"


def test_an_import_that_created_no_space_says_to_start_again(tmp_path):
    archive = tmp_path / "move.tar.age"
    archive.write_bytes(b"encrypted")
    digest = import_retry.sha256_file(archive)
    job = TenantImportJob.objects.create(
        source_archive_digest=digest, status=Status.FAILED, expires_at=timezone.now() + timedelta(days=1))
    with pytest.raises(SelfHostImportError) as refused:
        import_retry.retry_import(superadmin("retry-none"), job.pk, archive, digest)
    assert refused.value.code == "nothing_to_retry"


@pytest.mark.parametrize("loss", ["deleted", "demoted"])
def test_an_import_whose_requester_lost_authority_fails_instead_of_looping(monkeypatch, loss):
    # A platform account keeps its kind and flags for life, so "lost authority" is a requester who is no superadmin.
    actor = get_user_model().objects.create_user(f"finalizing-{loss}", f"finalizing-{loss}@example.test", "pw")
    job = TenantImportJob.objects.create(
        actor=None if loss == "deleted" else actor, target_makerspace=make_space(f"finalizing-{loss}"),
        source_archive_digest="a" * 64, status=Status.FINALIZING, expires_at=timezone.now() + timedelta(days=1))
    monkeypatch.setattr("apps.tenant_migration.tasks.run_import_job_task.delay",
                        lambda job_id, actor_id: run_import_job(job_id, actor_id=actor_id))
    alerts = []
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.safely", lambda **kwargs: alerts.append(kwargs))
    assert import_job_cleanup.resume_expired_finalizing_import_jobs(now=timezone.now()) == 1
    job.refresh_from_db()
    assert (job.status, job.failure_code) == (Status.FAILED, "forbidden")
    assert AuditLog.objects.filter(action="tenant_migration.import_run_refused", target_id=str(job.pk)).exists()
    assert [(alert["event"], alert["source"].pk, alert["recovered"]) for alert in alerts] == [
        ("tenant_import_failed", job.pk, False)]
