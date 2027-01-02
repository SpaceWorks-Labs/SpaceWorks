import json
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.audit import services as audit
from apps.backup.space_restore_apply import _rebuild_blind_indexes
from apps.data_export.reference_provenance import ReferenceProvenanceWriter
from apps.encryption.models_rotation import MakerspaceSearchKey
from apps.encryption.search import indexed_candidates
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces import lifecycle
from apps.makerspaces.models import Makerspace, MembershipRequest
from apps.payments.models import Payment
from apps.integrations.models_cutover import NotificationCutover
from apps.tenant_migration import cutover, receipts, selfhost_move
from apps.tenant_migration.preflight import SourcePreflightError, _check_live_checkouts
from apps.tenant_migration.import_job_cleanup import cleanup_expired_import_jobs
from apps.tenant_migration.middleware import _makerspace_ids
from apps.tenant_migration.models import MigratedOutHandoff, MigrationPairing, MigrationReceipt, SourceMigrationGate, TenantImportJob
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from apps.tenant_migration.portable_people import create_signing_person, merge_person_standing
from apps.tenant_migration.protocol_errors import TransitionConflictError
from apps.tenant_migration.row_references import _remap_foreign_keys
from apps.tenant_migration.target_creation import _available_slug
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.protocol_helpers import DIGEST, signed_envelope, source_pairing, superadmin, target_pairing
from tests.tenant_migration.test_cutover import _quiesce_source


pytestmark = pytest.mark.django_db(transaction=True)


def test_a_reopened_source_needs_a_new_pairing_and_can_retire_again(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    actor = superadmin("reopened-retire")
    source = Makerspace.objects.create(name="Reopened Source", slug="reopened-source")
    pairing, target, key = source_pairing(actor, source)
    gate = _quiesce_source(source, actor)
    first = cutover.retire_source(pairing=pairing, makerspace=source, actor=actor)
    cutover.reopen_source(
        pairing=pairing, makerspace=source, actor=actor,
        receipt_envelope=signed_envelope(pairing, MigrationReceipt.Operation.TARGET_ABORT, target, key),
    )
    with pytest.raises(TransitionConflictError, match="pairing was reopened") as caught:
        cutover.retire_source(pairing=pairing, makerspace=source, actor=actor)
    from apps.tenant_migration.views_common import protocol_error
    response = protocol_error(caught.value)
    assert response.status_code == 409
    assert response.data["code"] == "tenant_migration_conflict"
    gate.refresh_from_db()
    owner_id = uuid.uuid4()
    SourceMigrationGate.objects.filter(pk=gate.pk).update(
        state=SourceMigrationGate.State.QUIESCED, owner_id=owner_id,
        archive_records=[{"archive_digest": DIGEST, "owner_id": str(owner_id), "fencing_token": gate.fencing_token}],
        quiesced_at=timezone.now(), heartbeat_at=timezone.now(), lease_expires_at=timezone.now() + timedelta(hours=1),
    )
    replacement, _, _ = source_pairing(actor, source)
    second = cutover.retire_source(pairing=replacement, makerspace=source, actor=actor)
    assert first["payload"]["receipt_id"] != second["payload"]["receipt_id"]
    assert MigratedOutHandoff.objects.filter(source_tenant=source).count() == 2
    assert MigratedOutHandoff.objects.get(source_tenant=source, reopened_at__isnull=True).pairing == replacement


def test_pairings_are_listed_with_the_twenty_newest_first(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    actor = superadmin("pairing-order")
    base, _, _ = target_pairing(actor)
    fields = ("source_tenant_id", "archive_digest", "source_deployment_id", "source_public_key",
              "source_fingerprint", "target_deployment_id", "target_public_key", "target_fingerprint")
    fixtures = [
        MigrationPairing(migration_id=uuid.uuid4(), approved_by=actor,
                         **{field: getattr(base, field) for field in fields})
        for _ in range(24)
    ]
    MigrationPairing.objects.bulk_create(fixtures)
    now = timezone.now()
    for index, row in enumerate((base, *fixtures)):
        MigrationPairing.objects.filter(pk=row.pk).update(approved_at=now + timedelta(seconds=index))
    assert list(MigrationPairing.objects.values_list("pk", flat=True)[:20]) == [
        row.pk for row in reversed(fixtures[-20:])
    ]


def test_peer_receipt_serializes_first_write_and_reuses_the_same_receipt(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    actor = superadmin("peer-replay")
    pairing, source, key = target_pairing(actor)
    operation = MigrationReceipt.Operation.SOURCE_CUTOVER
    envelope = signed_envelope(pairing, operation, source, key)
    with transaction.atomic(), CaptureQueriesContext(connection) as queries:
        receipt = receipts.verify_and_persist_peer_receipt(pairing, envelope, operation)
        replay = receipts.verify_and_persist_peer_receipt(pairing, envelope, operation)
    assert str(replay.pk) == str(receipt.pk)  # the new row still holds the text from the envelope
    assert MigrationReceipt.objects.filter(pairing=pairing, operation=operation).count() == 1
    assert any("tenant_migration_migrationpairing" in query["sql"] and "FOR UPDATE" in query["sql"]
               for query in queries.captured_queries)


def test_preflight_refuses_native_intent_after_hosted_session_expiry():
    space = Makerspace.objects.create(name="Rail", slug="native-rail")
    user = User.objects.create_user(username="rail-user")
    Payment.objects.bulk_create([Payment(
        makerspace=space, member=user, created_by=user, subject_type=Payment.SubjectType.BOOKING,
        subject_id=1, amount=Decimal("10.00"), currency="USD", provider=Payment.Provider.STRIPE,
        status=Payment.Status.PENDING, stripe_checkout_session_expired_at=timezone.now(),
        stripe_payment_intent_id="pi_pending", online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT,
    )])
    with pytest.raises(SourcePreflightError) as caught:
        _check_live_checkouts(space)
    assert caught.value.check == "unresolved_live_checkout"


def test_restore_rebuild_uses_existing_per_space_search_key():
    with enabled_encryption():
        space = Makerspace.objects.create(name="Search Key", slug="search-key")
        user = User.objects.create_user(username="ada-lovelace")
        MakerspaceSearchKey.objects.create(makerspace=space, version=1, salt=b"s" * 32, status="active")
        request = HardwareRequest.objects.create(
            makerspace=space, requester=user, requester_username=user.username, requester_name="Ada Lovelace",
        )
        _rebuild_blind_indexes(space)
        assert indexed_candidates(
            makerspace_id=space.pk, model_label="hardware_requests.HardwareRequest",
            field_name="requester_name", term="lovelace",
        ) == [request.pk]


@pytest.mark.parametrize("status", [User.AccessStatus.RESTRICTED, User.AccessStatus.SUSPENDED])
def test_portable_person_projection_and_creation_preserve_standing(status):
    from apps.data_export.archive import project_row
    from apps.tenant_migration.archive_stream import PORTABLE_DATASETS

    original = User.objects.create_user(username=f"source-{status}", access_status=status, restriction_reason="Unreturned tools")
    projected = project_row(PORTABLE_DATASETS["accounts.User"], original, set())
    restored = create_signing_person(projected, original.pk + 1000)
    assert restored.access_status == status
    assert restored.restriction_reason == "Unreturned tools"


def test_linked_person_keeps_stricter_standing_and_its_reason():
    actor = superadmin("link-standing")
    target = User.objects.create_user(username="linked-person", access_status="restricted", restriction_reason="Target reason")
    with transaction.atomic():
        merge_person_standing({"access_status": "active", "restriction_reason": ""}, target, actor)
        target.refresh_from_db()
        assert (target.access_status, target.restriction_reason) == ("restricted", "Target reason")
        merge_person_standing({"access_status": "suspended", "restriction_reason": "Source reason"}, target, actor)
    target.refresh_from_db()
    assert (target.access_status, target.restriction_reason) == ("suspended", "Source reason")


def test_active_import_survives_expiry_but_terminal_import_is_deleted(tmp_path):
    now = timezone.now()
    paths = [tmp_path / "live.age", tmp_path / "done.age"]
    for path in paths:
        path.write_bytes(b"encrypted")
    live, terminal = [
        TenantImportJob.objects.create(status=status, source_archive_digest="a" * 64,
                                       archive_path=str(path), expires_at=now - timedelta(seconds=1))
        for path, status in zip(paths, (TenantImportJob.Status.MATERIALIZING, TenantImportJob.Status.FAILED))
    ]
    assert cleanup_expired_import_jobs(now=now) == 1
    live.refresh_from_db()
    assert live.status == TenantImportJob.Status.MATERIALIZING and paths[0].exists()
    assert not TenantImportJob.objects.filter(pk=terminal.pk).exists() and not paths[1].exists()


def test_lock_resolution_includes_a_suspended_public_code():
    space = Makerspace.objects.create(name="Locked", slug="suspended-lock", lifecycle_state="suspended")
    match = SimpleNamespace(kwargs={"public_code": space.public_code})
    assert _makerspace_ids(SimpleNamespace(), match, set(), False) == (space.pk,)


def test_long_colliding_slug_stays_within_the_model_limit():
    slug = "a" * 45
    Makerspace.objects.create(name="Existing", slug=slug)
    available = _available_slug(slug, SimpleNamespace(pk=uuid.UUID(int=1)))
    assert available.endswith("-import-00000000")
    assert len(available) == Makerspace._meta.get_field("slug").max_length


def test_missing_move_actor_fails_the_move(tmp_path, settings):
    settings.BACKUP_OPS_DIR = tmp_path
    space = Makerspace.objects.create(name="Move", slug="move-missing-actor")
    move = SelfHostMoveRequest.objects.create(makerspace=space, status="exporting")
    failed = selfhost_move.run_export(move.pk, "recipient", 999999999)
    assert failed.status == "failed" and failed.failure_code == "actor_missing"


def test_selfhost_move_files_expire_and_space_purge_removes_fresh_files(tmp_path, settings):
    settings.SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS = 7
    actor = superadmin("artifact-retention")
    space = Makerspace.objects.create(name="Move", slug="move-retention")
    now = timezone.now()
    old_file, fresh_file = tmp_path / "old.age", tmp_path / "fresh.age"
    for file in (old_file, fresh_file):
        file.write_bytes(b"encrypted")
    old = SelfHostMoveRequest.objects.create(makerspace=space, status="exported", artifact_path=str(old_file))
    fresh = SelfHostMoveRequest.objects.create(makerspace=space, status="exported", artifact_path=str(fresh_file))
    SelfHostMoveRequest.objects.filter(pk=old.pk).update(updated_at=now - timedelta(days=8))
    assert selfhost_move.sweep_selfhost_move_artifacts(now=now) == 1
    old.refresh_from_db()
    assert old.artifact_path == "" and not old_file.exists() and fresh_file.exists()
    lifecycle.archive(space, actor)
    # This file's name keeps the shared fixture from activating notifications; a purge needs them.
    NotificationCutover.objects.update_or_create(pk=1, defaults={"route": "canonical", "activated_at": now})
    lifecycle.purge(space, actor)
    assert not fresh_file.exists()
    assert not SelfHostMoveRequest.objects.filter(pk=fresh.pk).exists()
    receipts = list(AuditLog.objects.filter(action="selfhost_move.artifact_discarded").values_list("meta", flat=True))
    assert len(receipts) == 2 and all(set(meta) == {"path_sha256"} for meta in receipts)


def test_member_role_is_resolved_once_per_import():
    space = Makerspace.objects.create(name="Member Role", slug="cached-member-role")
    role_id = space.roles.get(slug="member").pk
    references = SimpleNamespace(member_role_pk=None)
    columns = {field.column: None for field in MembershipRequest._meta.local_concrete_fields}
    with CaptureQueriesContext(connection) as queries:
        for source_role in (99, 100):
            row = {**columns, "assigned_role_id": source_role}
            assert _remap_foreign_keys(MembershipRequest, {}, row, None, None, space, references) is True
            assert row["assigned_role_id"] == role_id
    assert len(queries.captured_queries) == 1


@pytest.mark.parametrize("action, field", [
    ("card_template.deleted", "template_id"),
    ("event.ticket_type_changed", "ticket_type_id"),
])
def test_export_records_missing_audit_meta_target_as_provenance(tmp_path, action, field):
    space = Makerspace.objects.create(name="Audit", slug="audit-meta-target")
    row = audit.record(None, action, makerspace=space, meta={field: 92841})
    writer = ReferenceProvenanceWriter(tmp_path, space.pk)
    try:
        writer.prepare_rows("audit.AuditLog", [row])
        assert writer.project(row, "meta", row.meta) == {field: {"unresolved_source_id": 92841}}
    finally:
        writer.close()
    [provenance] = map(json.loads, writer.path.read_text(encoding="utf-8").splitlines())
    assert (provenance["field_name"], provenance["kind"]) == ("meta", "audit_unresolved_meta_ids")
    assert provenance["detail"]["references"][0]["source_target_id"] == "92841"
