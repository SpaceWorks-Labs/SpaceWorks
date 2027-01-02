"""The freeze of a failed run ends in the database, with its failure (backend-B08 F2). PostgreSQL."""
from datetime import timedelta
from unittest.mock import Mock
import uuid

import pytest
from django.db import transaction
from django.utils import timezone

from apps.accounts import pii_access
from apps.audit.models import AuditLog
from apps.data_export import storage
from apps.data_export.models import DataExportJob
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import selfhost_move, services_export_job, source_gate
from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError
from apps.tenant_migration.gate_locks import SOURCE_GATE_LOCK_NAMESPACE, _new_lock_connection
from apps.tenant_migration.gate_runtime import source_archive_write
from apps.tenant_migration.models import SourceMigrationGate, TenantDumpCapture
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from apps.tenant_migration.models_protocol import DisclosureClosureApproval, TenantMigrationExportJob
from apps.tenant_migration.source_gate_release import release_failed_run
from apps.tenant_migration.source_gate_sweep import release_interrupted_freezes
from tests.tenant_migration.source_gate_helpers import make_actor, make_space
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db(transaction=True)
State = SourceMigrationGate.State
RELEASED = "tenant_migration.source_gate_failed_run_released"


@pytest.fixture(autouse=True)
def no_drain(settings):
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0


def _export(space, actor, **values):
    job = DataExportJob.objects.create(
        makerspace=space, requested_by=actor, fidelity="PORTABLE", object_key=f"tenant-migrations/{uuid.uuid4()}",
        expires_at=timezone.now() + timedelta(days=1), **values)
    approval = DisclosureClosureApproval.objects.create(
        makerspace=space, closure_digest="c" * 64, identity_ids=[], approved_identity_ids=[], approved_by=actor)
    TenantMigrationExportJob.objects.create(
        export_job=job, disclosure_approval=approval, closure_digest="c" * 64, target_age_recipient="age1x")
    return job


def test_a_failed_upload_reopens_the_space_with_the_recorded_failure(monkeypatch):
    space, actor = make_space("failed-upload"), make_actor()
    job = _export(space, actor)
    pii_access.open_grant(actor, space, "Exporting the space for its move")

    def build(makerspace, output, *, actor, gate_owner_id, on_claim, **_kwargs):
        with source_gate.quiesced_snapshot(makerspace, actor, owner_id=gate_owner_id, on_claim=on_claim):
            with open(output, "wb") as handle:
                handle.write(b"archive")
        return output, {}, "a" * 64

    monkeypatch.setattr(services_export_job, "build_tenant_migration_archive", build)
    monkeypatch.setattr(services_export_job.storage, "upload_archive", Mock(side_effect=OSError("no bucket")))
    monkeypatch.setattr(services_export_job.storage, "delete_failed_upload", Mock())
    services_export_job.run_migration_export_job(job.pk)
    job.refresh_from_db()
    gate = SourceMigrationGate.objects.get(pk=space.pk)
    assert (job.status, gate.state, gate.owner_id) == (DataExportJob.Status.FAILED, State.OPEN, None)
    assert AuditLog.objects.filter(makerspace=space, action=RELEASED).count() == 1
    source_gate.claim(space, actor)  # a retry can start at once


def test_a_finished_export_is_recorded_while_its_own_freeze_holds(monkeypatch):
    """The real finalize: a frozen space refuses every other write (review pack G2-1)."""
    space, actor = make_space("finished-run"), make_actor()
    job = _export(space, actor)
    pii_access.open_grant(actor, space, "Exporting the space for its move")

    def build(makerspace, output, *, actor, gate_owner_id, on_claim, **_kwargs):
        with source_gate.quiesced_snapshot(makerspace, actor, owner_id=gate_owner_id, on_claim=on_claim):
            with open(output, "wb") as handle:
                handle.write(b"archive")
        manifest = {"snapshot_at": timezone.now().isoformat(), "row_counts": {}, "total_rows": 0}
        return output, manifest, "a" * 64

    monkeypatch.setattr(services_export_job, "build_tenant_migration_archive", build)
    monkeypatch.setattr(services_export_job.storage, "upload_archive", Mock())
    services_export_job.run_migration_export_job(job.pk)
    job.refresh_from_db()
    gate = SourceMigrationGate.objects.get(pk=space.pk)
    assert (job.status, gate.state, gate.owner_id) == (DataExportJob.Status.AVAILABLE, State.QUIESCED, job.pk)


def test_a_wait_as_long_as_the_copy_deadline_still_finishes(monkeypatch, settings):
    """Review G2-6: the run's deadline covers the wait in the freeze as well as the work after it."""
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = settings.DATA_EXPORT_DEADLINE_SECONDS = 900
    space, actor = make_space("long-wait"), make_actor()
    job = _export(space, actor)
    pii_access.open_grant(actor, space, "Exporting the space for its move")
    real, waited = timezone.now, [timedelta()]
    monkeypatch.setattr(timezone, "now", lambda: real() + waited[0])

    def pass_time(seconds):
        waited[0] += timedelta(seconds=seconds + 1)

    def build(makerspace, output, *, actor, gate_owner_id, on_claim, **_kwargs):
        with source_gate.quiesced_snapshot(
                makerspace, actor, owner_id=gate_owner_id, on_claim=on_claim, sleep=pass_time):
            with open(output, "wb") as handle:
                handle.write(b"archive")
        manifest = {"snapshot_at": timezone.now().isoformat(), "row_counts": {}, "total_rows": 0}
        return output, manifest, "a" * 64

    monkeypatch.setattr(services_export_job, "build_tenant_migration_archive", build)
    monkeypatch.setattr(services_export_job.storage, "upload_archive",
                        lambda key, *_a: storage.require_running(DataExportJob.objects.get(object_key=key)))
    services_export_job.run_migration_export_job(job.pk)
    job.refresh_from_db()
    assert waited[0] >= timedelta(seconds=900)
    assert job.status == DataExportJob.Status.AVAILABLE


def test_a_finished_freeze_gives_no_authority_to_record_the_export():
    """Review G2-8: once an operator reopened the space, the run may not be recorded as available."""
    space, actor = make_space("reopened-run"), make_actor()
    lease = source_gate.claim(space, actor)
    source_gate.reopen_after_verified_abort(space, actor)
    with pytest.raises(SourceMigrationOwnershipError):
        with source_archive_write(space.pk, lease.owner_id, lease.fencing_token):
            pytest.fail("An ended freeze still gave write authority")


def test_a_stale_worker_never_ends_a_newer_freeze():
    space, actor = make_space("stale-worker"), make_actor()
    first = source_gate.claim(space, actor)
    source_gate.reopen_after_verified_abort(space, actor)
    second = source_gate.claim(space, actor)
    with transaction.atomic():
        assert release_failed_run(first) is False
    gate = SourceMigrationGate.objects.get(pk=space.pk)
    assert (gate.state, gate.owner_id, gate.fencing_token) == (State.DRAINING, second.owner_id, second.fencing_token)


def test_a_failure_that_does_not_commit_keeps_the_freeze():
    space, actor = make_space("rolled-back"), make_actor()
    lease = source_gate.claim(space, actor)
    with pytest.raises(RuntimeError), transaction.atomic():
        assert release_failed_run(lease) is True
        raise RuntimeError("the failure row was not saved")
    assert SourceMigrationGate.objects.get(pk=space.pk).state == State.DRAINING


def test_the_sweep_ends_the_freeze_of_a_killed_export_but_not_of_a_live_one():
    space, actor = make_space("killed-worker"), make_actor()
    past = timezone.now() - timedelta(minutes=5)
    job = _export(space, actor, status=DataExportJob.Status.RUNNING, started_at=past, deadline_at=past)
    source_gate.claim(space, actor, owner_id=job.pk)
    holder = _new_lock_connection()
    try:
        with holder.cursor() as cursor:  # what a worker inside its snapshot holds
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [SOURCE_GATE_LOCK_NAMESPACE, space.pk])
        assert release_interrupted_freezes() == 0
    finally:
        holder.close()
    assert release_interrupted_freezes() == 1
    job.refresh_from_db()
    assert job.status == DataExportJob.Status.FAILED
    assert SourceMigrationGate.objects.get(pk=space.pk).state == State.OPEN


def test_the_sweep_fails_a_killed_capture_and_keeps_a_finished_export_frozen():
    actor = make_actor()
    captured, exported = make_space("killed-capture"), make_space("finished-export")
    capture = TenantDumpCapture.objects.create(
        makerspace=captured, requested_by=actor, source_deployment_identity={}, source_makerspace_id=captured.pk,
        source_makerspace_slug=captured.slug, tenant_recipients=[], source_encryption_mode=False,
        status=TenantDumpCapture.Status.CAPTURING)
    source_gate.claim(captured, actor, owner_id=capture.pk, purpose=SourceMigrationGate.Purpose.COPY_CAPTURE)
    SourceMigrationGate.objects.filter(pk=captured.pk).update(lease_expires_at=timezone.now() - timedelta(minutes=1))
    job = _export(exported, actor, status=DataExportJob.Status.AVAILABLE)
    source_gate.claim(exported, actor, owner_id=job.pk)
    assert release_interrupted_freezes() == 1
    capture.refresh_from_db()
    assert capture.status == TenantDumpCapture.Status.FAILED
    assert SourceMigrationGate.objects.get(pk=captured.pk).state == State.OPEN
    assert SourceMigrationGate.objects.get(pk=exported.pk).state == State.DRAINING


@pytest.mark.usefixtures("source_ready")
def test_a_new_move_attempt_ends_the_freeze_the_earlier_one_left(monkeypatch):
    """B08-r2 F6: the new attempt replaces the only record that names the earlier freeze."""
    space, actor, earlier = make_space("second-attempt"), make_actor(), uuid.uuid4()
    pii_access.open_grant(actor, space, "Exporting the space for its move")
    monkeypatch.setattr(selfhost_move, "canonical_one_shot_recipient", lambda _raw: ("age1x", "f" * 16))
    monkeypatch.setattr(selfhost_move, "_dispatch", lambda *_a: None)
    move = SelfHostMoveRequest.objects.create(
        makerspace=space, status=SelfHostMoveRequest.Status.FAILED, export_attempt=earlier)
    source_gate.claim(space, actor, owner_id=earlier)
    holder = _new_lock_connection()
    try:
        with holder.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [SOURCE_GATE_LOCK_NAMESPACE, space.pk])
        with pytest.raises(selfhost_move.MoveConflict) as refused:
            selfhost_move.start_export(actor, move, "age1x")
        assert refused.value.code == "move_export_finishing"
    finally:
        holder.close()
    started = selfhost_move.start_export(actor, move, "age1x")
    assert started.export_attempt != earlier
    assert SourceMigrationGate.objects.get(pk=space.pk).state == State.OPEN


def test_a_space_paused_during_the_export_is_still_unfrozen(monkeypatch):
    """Review G2-4: the failure write is refused there, the release is not."""
    space, actor = make_space("paused-run"), make_actor()
    job = _export(space, actor, status=DataExportJob.Status.RUNNING)
    source_gate.claim(space, actor, owner_id=job.pk)
    DataExportJob.objects.filter(pk=job.pk).update(
        started_at=timezone.now() - timedelta(hours=1), deadline_at=timezone.now() - timedelta(minutes=5))
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    assert release_interrupted_freezes() == 1
    assert SourceMigrationGate.objects.get(pk=space.pk).state == State.OPEN
