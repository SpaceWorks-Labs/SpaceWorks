"""``--retry`` against the object cleanup, in both orders (backend-B07-r2 F2)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.tenant_migration import import_job_cleanup, import_retry, import_rollback, object_storage
from apps.tenant_migration.import_run_lock import import_run_lock
from apps.tenant_migration.models import TenantImportJob, TenantImportObject
from apps.tenant_migration.selfhost_move_import import SelfHostImportError
from tests.tenant_migration.object_helpers import encryption_key, memory_objects  # noqa: F401
from tests.tenant_migration.protocol_helpers import superadmin
from tests.tenant_migration.test_finalization_retry import _archive, _case, _fail_integrity

pytestmark = pytest.mark.django_db(transaction=True)
Status, State = TenantImportJob.Status, TenantImportObject.State


def _failed_offline(case, monkeypatch, tmp_path):
    """A failed import whose own rollback did not finish, as after a long storage outage."""
    _fail_integrity(case, monkeypatch)
    archive, digest = _archive(case, monkeypatch, tmp_path)
    TenantImportJob.objects.filter(pk=case.job.pk).update(run_request={"offline": True})
    case.job.import_objects.update(state=State.FAILED)
    return archive, digest


def test_a_retry_that_finished_first_keeps_every_file(memory_objects, monkeypatch, tmp_path):
    with _case("race-retry-first", memory_objects) as case:
        archive, digest = _failed_offline(case, monkeypatch, tmp_path)
        actor, real, revived = superadmin("race-retry-first"), import_rollback.rollback_dead_import, []

        def after_the_retry(job_id, **kwargs):
            # The cleanup has selected the job already; the operator's retry completes before its turn.
            revived.append(import_retry.retry_import(actor, job_id, archive, digest))
            return real(job_id, **kwargs)

        monkeypatch.setattr(import_rollback, "rollback_dead_import", after_the_retry)
        assert import_job_cleanup.cleanup_abandoned_import_objects(now=timezone.now()) == 0
        assert revived[0].status == Status.COMPLETED
        assert revived[0].target_makerspace.lifecycle_state == "active"
        rows = list(case.job.import_objects.all())
        assert rows and {row.state for row in rows} == {State.VERIFIED}
        assert all(object_storage.object_exists(row.bucket_kind, row.target_key) for row in rows)


def test_the_cleanup_skips_a_job_a_retry_holds(memory_objects, monkeypatch, tmp_path):
    with _case("race-lock-held", memory_objects) as case:
        _failed_offline(case, monkeypatch, tmp_path)
        with import_run_lock(case.job.pk) as retry:
            assert retry.acquired
            assert import_job_cleanup.cleanup_abandoned_import_objects(now=timezone.now()) == 0
        assert not case.job.import_objects.filter(state=State.ROLLED_BACK).exists()


def test_a_cleanup_that_came_first_makes_the_retry_wait_and_then_work(memory_objects, monkeypatch, tmp_path):
    with _case("race-cleanup-first", memory_objects) as case:
        archive, digest = _failed_offline(case, monkeypatch, tmp_path)
        actor, real, refused = superadmin("race-cleanup-first"), import_rollback.rollback_import_objects, []

        def while_cleaning(job):
            with pytest.raises(SelfHostImportError) as error:
                import_retry.retry_import(actor, job.pk, archive, digest)
            refused.append(error.value.code)
            return real(job)

        monkeypatch.setattr(import_rollback, "rollback_import_objects", while_cleaning)
        assert import_job_cleanup.cleanup_abandoned_import_objects(now=timezone.now()) == 1
        assert refused == ["import_running"]
        assert import_retry.retry_import(actor, case.job.pk, archive, digest).status == Status.COMPLETED


def test_the_cleanup_cannot_delete_between_the_check_and_the_switch(memory_objects, monkeypatch):
    from apps.tenant_migration import object_verification, selfhost_move_import
    from apps.tenant_migration.materialization import materialize_tenant

    with _case("race-activate", memory_objects) as case:
        materialize_tenant(case.root, case.job, case.carried)
        TenantImportJob.objects.filter(pk=case.job.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        real, cleaned = object_verification.verify_import_objects, []

        def then_the_cleanup(job):
            real(job)
            cleaned.append(import_rollback.rollback_dead_import(job.pk))

        monkeypatch.setattr(object_verification, "verify_import_objects", then_the_cleanup)
        selfhost_move_import._activate(case.job)
        assert cleaned == [False]
        assert set(case.job.import_objects.values_list("state", flat=True)) == {State.VERIFIED}
        case.job.refresh_from_db()
        assert case.job.target_makerspace.lifecycle_state == "active"
        with import_run_lock(case.job.pk) as other, pytest.raises(SelfHostImportError) as busy:
            assert other.acquired
            selfhost_move_import._activate(case.job)
        assert busy.value.code == "import_running"


def test_a_completed_import_whose_files_were_cleaned_up_is_finished_by_a_retry(memory_objects, monkeypatch, tmp_path):
    from apps.tenant_migration.materialization import materialize_tenant

    with _case("race-completed", memory_objects) as case:
        materialize_tenant(case.root, case.job, case.carried)
        archive, digest = _archive(case, monkeypatch, tmp_path)
        TenantImportJob.objects.filter(pk=case.job.pk).update(
            run_request={"offline": True}, expires_at=timezone.now() - timedelta(hours=1))
        assert import_rollback.rollback_dead_import(case.job.pk)
        assert set(case.job.import_objects.values_list("state", flat=True)) == {State.ROLLED_BACK}

        job = import_retry.retry_import(superadmin("race-completed"), case.job.pk, archive, digest)

        assert (job.status, job.target_makerspace.lifecycle_state) == (Status.COMPLETED, "active")
        rows = list(job.import_objects.all())
        assert rows and {row.state for row in rows} == {State.VERIFIED}
        assert all(object_storage.object_exists(row.bucket_kind, row.target_key) for row in rows)


def test_an_expired_import_that_went_live_meanwhile_is_left_alone(memory_objects):
    with _case("race-active", memory_objects) as case:
        from apps.tenant_migration.materialization import materialize_tenant

        materialize_tenant(case.root, case.job, case.carried)
        TenantImportJob.objects.filter(pk=case.job.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        case.job.refresh_from_db()
        type(case.job.target_makerspace).objects.filter(pk=case.job.target_makerspace_id).update(
            lifecycle_state="active")
        assert not import_rollback.rollback_dead_import(case.job.pk)
        assert set(case.job.import_objects.values_list("state", flat=True)) == {State.VERIFIED}
