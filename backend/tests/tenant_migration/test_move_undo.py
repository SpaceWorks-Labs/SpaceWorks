"""A move that ended badly can always be undone (decision 2269, backend-B07-r2 F1)."""
import uuid
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import cutover
from apps.tenant_migration.archive_abort import ArchiveAbortedError
from apps.tenant_migration.import_job_cleanup import cleanup_expired_import_jobs
from apps.tenant_migration.models import MigratedOutHandoff, MigrationReceipt, SourceMigrationGate, TenantImportJob
from apps.tenant_migration.models_import_job import ImportIdentityDecision
from apps.tenant_migration.protocol_errors import ReceiptReplayError, TransitionConflictError
from apps.tenant_migration.models_protocol import ReceiptConsumption
from apps.tenant_migration.receipts import verify_and_persist_peer_receipt
from tests.accounts.reauth_helpers import session_token
from tests.tenant_migration.protocol_helpers import (
    DIGEST, import_job, signed_envelope, source_pairing, superadmin, target_pairing,
)
from tests.tenant_migration.test_cutover_http_gate_locks import _export, _quiesced_gate

pytestmark = pytest.mark.django_db(transaction=True)
Status = TenantImportJob.Status
FORCE = "tenant-migration-source-force-reopen"


@pytest.fixture(autouse=True)
def encryption_key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")


def _spaceless(pairing, status, **fields):
    return TenantImportJob.objects.create(**{
        "id": pairing.migration_id, "source_archive_digest": pairing.archive_digest, "status": status,
        "expires_at": timezone.now() + timedelta(days=1), **fields})


def _client(user, *, recent=False, monkeypatch=None):
    # A platform session is only accepted from a platform origin.
    client = APIClient(**({"HTTP_ORIGIN": settings.PLATFORM_STAFF_ORIGINS[0]} if settings.PLATFORM_STAFF_ORIGINS else {}))
    client.force_authenticate(user, token=session_token(user))
    if recent:
        monkeypatch.setattr("apps.tenant_migration.views_reopen.require_recent_reauth", lambda _request: None)
    return client


def _retired(suffix):
    actor = superadmin(suffix)
    space = Makerspace.objects.create(name=f"Forge {suffix}", slug=suffix)
    owner = uuid.uuid4()
    _quiesced_gate(space, actor, owner)
    _export(space, actor, owner)
    pairing, target, key = source_pairing(actor, space)
    cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    return actor, space, pairing, (target, key)


# --- on the new server -----------------------------------------------------------------------------

@pytest.mark.parametrize("status", [
    Status.FAILED, Status.UPLOADING, Status.PENDING, Status.AWAITING_IDENTITY, Status.READY, Status.ABANDONED])
def test_an_import_without_a_space_gives_its_abort_receipt_and_can_never_run(status):
    actor = superadmin(f"undo-{status}")
    pairing, _source, _key = target_pairing(actor)
    job = _spaceless(pairing, status)
    url = reverse("tenant-migration-target-abort", args=(job.pk, pairing.pk))
    response = _client(actor).post(url, {}, format="json")
    assert response.status_code == 200, response.data
    receipt = response.data["receipt"]
    assert receipt["payload"]["operation"] == "target_abort"
    job.refresh_from_db()
    assert job.status == Status.ABANDONED and job.terminal_at
    assert _client(actor).post(url, {}, format="json").data["receipt"] == receipt
    assert AuditLog.objects.filter(action="tenant_migration.target_aborted").count() == 1

    from apps.tenant_migration.services_import_job import claim_import_job
    with pytest.raises(ArchiveAbortedError):  # the receipt speaks for the archive (backend-B07-r3 F1)
        claim_import_job(actor=actor, job=job)
    job.refresh_from_db()
    assert job.status == Status.ABANDONED


@pytest.mark.parametrize("status", [Status.MATERIALIZING, Status.FINALIZING])
def test_a_running_import_without_a_space_yet_is_not_aborted(status):
    actor = superadmin(f"undo-run-{status}")
    pairing, _source, _key = target_pairing(actor)
    job = _spaceless(pairing, status)
    with pytest.raises(TransitionConflictError):
        cutover.abort_target(pairing=pairing, import_job=job, actor=actor)
    job.refresh_from_db()
    assert job.status == status


def test_a_failed_import_that_has_a_space_is_aborted_too():
    actor = superadmin("undo-space")
    pairing, _source, _key = target_pairing(actor)
    job = import_job(pairing, status=Status.FAILED)
    receipt = cutover.abort_target(pairing=pairing, import_job=job, actor=actor)
    assert receipt["payload"]["operation"] == "target_abort"
    job.target_makerspace.refresh_from_db()
    assert job.target_makerspace.lifecycle_state == "aborted"


@pytest.mark.parametrize("own_space", [False, True])
@pytest.mark.parametrize("state, status, offline, refused", [
    ("active", Status.COMPLETED, True, True), ("active", Status.COMPLETED, False, True),
    ("suspended", Status.COMPLETED, True, True), (None, Status.MATERIALIZING, True, True),
    ("importing", Status.FINALIZING, True, True), ("importing", Status.COMPLETED, True, False),
    ("importing", Status.FAILED, True, False), ("aborted", Status.COMPLETED, True, False),
])
def test_no_abort_while_another_copy_of_the_archive_is_live_or_running(own_space, state, status, offline, refused):
    actor = superadmin("undo-copy")
    pairing, _source, _key = target_pairing(actor)
    job = import_job(pairing) if own_space else _spaceless(pairing, Status.FAILED)
    copy = state and Makerspace.objects.create(name="Copy", slug="undo-copy", lifecycle_state=state)
    TenantImportJob.objects.create(
        source_archive_digest=pairing.archive_digest, target_makerspace=copy, status=status,
        run_request={"offline": offline}, expires_at=timezone.now() + timedelta(days=1))
    if refused:
        with pytest.raises(TransitionConflictError):
            cutover.abort_target(pairing=pairing, import_job=job, actor=actor)
        assert not MigrationReceipt.objects.filter(pairing=pairing).exists()
    else:
        assert cutover.abort_target(pairing=pairing, import_job=job, actor=actor)


def test_an_archived_copy_blocks_the_abort_and_the_message_names_the_way_on():
    actor = superadmin("undo-archived")
    pairing, _source, _key = target_pairing(actor)
    copy = Makerspace.objects.create(name="Copy", slug="undo-archived", archived_at=timezone.now())
    TenantImportJob.objects.create(source_archive_digest=pairing.archive_digest, target_makerspace=copy,
                                   status=Status.COMPLETED, expires_at=timezone.now() + timedelta(days=1))
    with pytest.raises(TransitionConflictError, match="Archive it and delete it for good"):
        cutover.abort_target(pairing=pairing, import_job=_spaceless(pairing, Status.FAILED), actor=actor)


def test_an_expired_paired_import_drops_its_private_data_but_can_still_be_aborted(tmp_path):
    actor = superadmin("undo-expired")
    pairing, _source, _key = target_pairing(actor)
    archive = tmp_path / "move.tar.age"
    archive.write_bytes(b"encrypted")
    now = timezone.now()
    job = _spaceless(pairing, Status.AWAITING_IDENTITY, archive_path=str(archive), expires_at=now - timedelta(hours=1))
    ImportIdentityDecision.objects.create(job=job, source_user_id="7", source_email="person@example.test",
        identity_resolution="create_walk_in", membership_disposition="no_membership")
    plain = TenantImportJob.objects.create(
        source_archive_digest="b" * 64, status=Status.READY, expires_at=now - timedelta(hours=1))

    assert cleanup_expired_import_jobs(now=now) == 2
    assert not TenantImportJob.objects.filter(pk=plain.pk).exists()
    job.refresh_from_db()
    assert (job.status, job.failure_code, job.archive_path) == (Status.ABANDONED, "expired", "")
    assert not archive.exists() and not job.identity_decisions.exists()

    receipt = cutover.abort_target(pairing=pairing, import_job=job, actor=actor)
    assert receipt["payload"]["migration_id"] == str(job.pk)


def test_a_kept_import_never_blocks_the_next_ones_and_goes_once_its_receipt_exists():
    from apps.operations.models import PeriodicTaskRun
    actor, now = superadmin("undo-kept"), timezone.now()
    pairing, _source, _key = target_pairing(actor)
    kept = _spaceless(pairing, Status.FAILED, expires_at=now - timedelta(days=9))
    other = TenantImportJob.objects.create(
        source_archive_digest="b" * 64, status=Status.FAILED, expires_at=now - timedelta(hours=1))
    assert cleanup_expired_import_jobs(now=now, batch_size=1) == 1
    assert TenantImportJob.objects.filter(pk=kept.pk).exists()
    assert not TenantImportJob.objects.filter(pk=other.pk).exists()
    cutover.abort_target(pairing=pairing, import_job=kept, actor=actor)
    # The operator has the normal retention time to fetch the receipt from the card (backend-B07-r3 F3).
    PeriodicTaskRun.objects.all().delete()
    assert cleanup_expired_import_jobs(now=now + timedelta(minutes=5)) == 0
    kept.refresh_from_db()
    assert (kept.status, kept.archive_path, kept.identity_decisions.count()) == (Status.ABANDONED, "", 0)
    PeriodicTaskRun.objects.all().delete()
    later = timezone.now() + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS + 60)
    assert cleanup_expired_import_jobs(now=later) == 1
    assert not TenantImportJob.objects.filter(pk=kept.pk).exists()


def test_the_pairing_list_says_where_an_abort_receipt_can_be_signed_or_shown():
    actor = superadmin("undo-list")
    here, _source, _key = target_pairing(actor)
    away, _target, _key = source_pairing(actor, Makerspace.objects.create(name="Away", slug="undo-list"))
    client = _client(actor)

    def shown():
        rows = client.get(reverse("tenant-migration-pairings")).data
        return {str(row["id"]): (row["target_here"], row["abort_signed"]) for row in rows}

    assert shown() == {str(here.pk): (True, False), str(away.pk): (False, False)}
    cutover.abort_target(pairing=here, import_job=None, actor=actor)
    assert shown()[str(here.pk)] == (True, True)

    live, source, key = target_pairing(actor)
    with transaction.atomic():
        receipt = verify_and_persist_peer_receipt(
            live, signed_envelope(live, "source_cutover", source, key), MigrationReceipt.Operation.SOURCE_CUTOVER)
    ReceiptConsumption.objects.create(receipt=receipt, purpose="activate_target", consumed_by=actor)
    rows = {str(row["id"]): row["activated_here"] for row in client.get(reverse("tenant-migration-pairings")).data}
    assert rows == {str(here.pk): False, str(away.pk): False, str(live.pk): True}


def test_an_import_deleted_before_it_was_paired_can_still_be_aborted():
    actor = superadmin("undo-gone")
    pairing, _source, _key = target_pairing(actor)
    client = _client(actor)
    good = client.post(reverse("tenant-migration-target-abort", args=(pairing.migration_id, pairing.pk)), {},
                       format="json")
    assert good.status_code == 200 and good.data["receipt"]["payload"]["archive_digest"] == DIGEST
    other = client.post(reverse("tenant-migration-target-abort", args=(uuid.uuid4(), pairing.pk)), {}, format="json")
    assert other.status_code == 404


# --- on the source: the new server is gone for good --------------------------------------------------

def _force(client, space, pairing, name):
    return client.post(reverse(FORCE, args=(space.pk, pairing.pk)), {"confirm": name}, format="json")


def test_a_dead_target_is_undone_by_name_and_recent_sign_in(monkeypatch):
    actor, space, pairing, _peer = _retired("undo-dead")
    old = _client(actor)
    refused = _force(old, space, pairing, space.name)
    assert refused.status_code == 403 and refused.data["code"] == "recent_reauth_required"
    client = _client(actor, recent=True, monkeypatch=monkeypatch)
    assert _force(client, space, pairing, "Something else").status_code == 400
    space.refresh_from_db()
    assert space.archived_at is not None

    assert _force(client, space, pairing, space.name).status_code == 204
    space.refresh_from_db()
    handoff = MigratedOutHandoff.objects.get(pairing=pairing)
    assert space.archived_at is None
    assert handoff.reopened_at and handoff.reopened_by == actor and handoff.abort_receipt is None
    assert SourceMigrationGate.objects.get(makerspace=space).state == SourceMigrationGate.State.OPEN
    assert AuditLog.objects.filter(
        action="tenant_migration.source_reopened_without_receipt", makerspace=space, actor=actor).count() == 1
    assert _force(client, space, pairing, space.name).status_code == 409


def test_after_a_forced_reopen_the_old_pairing_cannot_retire_or_reopen_again(monkeypatch):
    actor, space, pairing, (target, key) = _retired("undo-after")
    assert _force(_client(actor, recent=True, monkeypatch=monkeypatch), space, pairing, space.name).status_code == 204
    space.refresh_from_db()
    with pytest.raises(TransitionConflictError):
        cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    late = signed_envelope(pairing, "target_abort", target, key)
    with pytest.raises((TransitionConflictError, ReceiptReplayError)):
        cutover.reopen_source(pairing=pairing, makerspace=space, receipt_envelope=late, actor=actor)


def test_a_space_that_did_not_move_has_nothing_to_undo(monkeypatch):
    actor = superadmin("undo-live")
    space = Makerspace.objects.create(name="Live", slug="undo-live")
    pairing, _target, _key = source_pairing(actor, space)
    other = Makerspace.objects.create(name="Other", slug="undo-other")
    client = _client(actor, recent=True, monkeypatch=monkeypatch)
    assert _force(client, space, pairing, "Live").status_code == 409
    assert _force(client, other, pairing, "Other").status_code == 404
    person = User.objects.create_user(username="undo-person", email="undo-person@example.test", password="pw")
    assert _force(_client(person), space, pairing, "Live").status_code == 404  # an outsider learns nothing (593)
