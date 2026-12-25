"""After an abort receipt, no copy of that archive goes live here, by any path (backend-B07-r3 F1)."""
from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.tenant_migration import archive_abort, cutover, import_retry, selfhost_move_import
from apps.tenant_migration.archive_abort import ArchiveAbortedError
from apps.tenant_migration.models import TenantImportJob
from apps.tenant_migration.services_import_job import claim_import_job
from tests.tenant_migration.object_helpers import encryption_key, memory_objects  # noqa: F401
from tests.tenant_migration.protocol_helpers import DIGEST, import_job, signed_envelope, superadmin, target_pairing
from tests.tenant_migration.test_finalization_retry import _archive, _case

pytestmark = pytest.mark.django_db(transaction=True)
Status = TenantImportJob.Status


def _job(status, digest=DIGEST, **fields):
    return TenantImportJob.objects.create(
        source_archive_digest=digest, status=status, expires_at=timezone.now() + timedelta(days=1), **fields)


def _sign_abort(actor, digest=DIGEST):
    pairing, _source, _key = target_pairing(actor)
    type(pairing).objects.filter(pk=pairing.pk).update(archive_digest=digest)
    pairing.refresh_from_db()
    return cutover.abort_target(
        pairing=pairing, import_job=_job(Status.FAILED, digest, id=pairing.migration_id), actor=actor)


def test_the_command_refuses_the_old_file_before_it_copies_it(tmp_path, settings):
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    actor, archive = superadmin("abort-cli"), tmp_path / "move.tar.age"
    archive.write_bytes(b"encrypted")
    _sign_abort(actor)
    with pytest.raises(ArchiveAbortedError) as refused:
        selfhost_move_import.import_selfhost_move(actor, archive, DIGEST)
    assert refused.value.code == "archive_aborted"
    assert not (tmp_path / "ops").exists()


def test_a_ready_import_of_the_same_file_cannot_start():
    actor = superadmin("abort-ready")
    ready, other = _job(Status.READY), _job(Status.READY, "b" * 64)
    _sign_abort(actor)
    with pytest.raises(ArchiveAbortedError):
        claim_import_job(actor=actor, job=ready, offline=True)
    assert claim_import_job(actor=actor, job=other, offline=True).status == Status.MATERIALIZING


def test_a_hand_carried_copy_that_was_on_its_way_never_goes_live(memory_objects, monkeypatch, tmp_path):
    from apps.tenant_migration.materialization import materialize_tenant

    with _case("abort-copy", memory_objects) as case:
        archive, digest = _archive(case, monkeypatch, tmp_path)
        actor = superadmin("abort-copy")
        case.job.refresh_from_db()
        materialize_tenant(case.root, case.job, case.carried)
        TenantImportJob.objects.filter(pk=case.job.pk).update(run_request={"offline": True})
        case.job.refresh_from_db()
        assert case.job.status == Status.COMPLETED
        _sign_abort(actor, digest)
        with pytest.raises(ArchiveAbortedError):
            selfhost_move_import._activate(case.job)
        with pytest.raises(ArchiveAbortedError):
            import_retry.retry_import(actor, case.job.pk, archive, digest)
        case.job.target_makerspace.refresh_from_db()
        assert case.job.target_makerspace.lifecycle_state == "importing"


def test_without_an_abort_a_hand_carried_copy_goes_live(memory_objects, monkeypatch, tmp_path):
    from apps.tenant_migration.materialization import materialize_tenant

    with _case("abort-none", memory_objects) as case:
        _archive(case, monkeypatch, tmp_path)
        _sign_abort(superadmin("abort-none"), "b" * 64)
        case.job.refresh_from_db()
        materialize_tenant(case.root, case.job, case.carried)
        case.job.refresh_from_db()
        selfhost_move_import._activate(case.job)
        case.job.target_makerspace.refresh_from_db()
        assert case.job.target_makerspace.lifecycle_state == "active"


def test_a_second_paired_import_of_the_same_file_is_refused_too(monkeypatch):
    actor = superadmin("abort-second")
    first, _source, _key = target_pairing(actor)
    second, source, key = target_pairing(actor)
    job = import_job(second)
    cutover.abort_target(pairing=first, import_job=_job(Status.FAILED, id=first.migration_id), actor=actor)
    monkeypatch.setattr("apps.tenant_migration.target_cutover.verify_import_objects", lambda _job: None)
    with pytest.raises(ArchiveAbortedError):
        cutover.activate_target(pairing=second, import_job=job, actor=actor,
                                receipt_envelope=signed_envelope(second, "source_cutover", source, key))
    assert Makerspace.objects.get(pk=job.target_makerspace_id).lifecycle_state == "importing"


def test_signing_waits_for_a_copy_that_is_going_live():
    """Both sides take one lock on the archive, and hold it to the end of their transaction."""
    with transaction.atomic():
        archive_abort.lock_archive(DIGEST.upper())
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND classid=%s AND granted",
                           [archive_abort.ARCHIVE_LOCK_NAMESPACE])
            assert cursor.fetchone()[0] == 1


@pytest.mark.parametrize("same_file", [True, False])
def test_the_second_of_two_ready_imports_of_one_space_cannot_start(same_file):
    from apps.tenant_migration.second_copy import SecondCopyError

    actor = superadmin("copy-two")
    source = {"source_deployment_id": "old-server", "source_makerspace_id": "41"}
    first, second = _job(Status.READY, **source), _job(Status.READY, DIGEST if same_file else "b" * 64, **source)
    assert claim_import_job(actor=actor, job=first, offline=True).status == Status.MATERIALIZING
    with pytest.raises(SecondCopyError) as refused:
        claim_import_job(actor=actor, job=second, offline=True)
    assert refused.value.code == "import_unfinished" and f"--retry {first.pk}" in str(refused.value)
    second.refresh_from_db()
    assert second.status == Status.READY
