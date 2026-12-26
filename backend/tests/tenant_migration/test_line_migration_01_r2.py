"""line-migration-01-r2: reviewed unresolved audit calls (F1) and fenced, sweepable move exports (F2)."""
from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from django.utils import timezone

from apps.backup import platform_key_rotation
from apps.backup.recipients_bech32 import convert_bits, encode
from apps.tenant_migration import admission, archive_envelope, selfhost_move
from apps.tenant_migration.audit_reference_guards import (
    DETECTOR_CATEGORIES,
    UNRESOLVED_ALLOWLIST,
    AuditMetaDiscovery,
    unresolved_allowlist,
    validate_audit_meta_references,
)
from apps.tenant_migration.audit_references import AUDIT_META_REFERENCES, AuditReferenceDisposition
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from apps.tenant_migration.reference_guards import ReferenceRegistryError
from apps.tenant_migration.semantic_remap import _remap_audit_dict
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)


def age_recipient(seed):
    return encode("age", convert_bits(bytes([seed]) * 32, 8, 5, pad=True))


# ---------------------------------------------------------------- F1


def test_every_pinned_unresolved_audit_call_has_a_reviewed_reason():
    entries = json.loads(UNRESOLVED_ALLOWLIST.read_text(encoding="utf-8"))
    assert entries
    for entry in entries:
        assert entry["category"] in DETECTOR_CATEGORIES, entry["path"]
        assert entry["reason"].strip() and entry["reason"] not in DETECTOR_CATEGORIES, entry["path"]
    assert sum(unresolved_allowlist().values()) == sum(entry["count"] for entry in entries)


def test_an_allow_list_entry_that_only_names_the_detector_category_is_refused(tmp_path):
    path = tmp_path / "unresolved.json"
    path.write_text(json.dumps([
        {"path": "x.py", "category": "dynamic action", "fingerprint": "f", "count": 1, "reason": "dynamic action"},
    ]), encoding="utf-8")
    with pytest.raises(ReferenceRegistryError, match="reviewed reason"):
        unresolved_allowlist(path)
    path.write_text(json.dumps([
        {"path": "x.py", "reason": "dynamic action", "fingerprint": "f", "count": 1},  # the round-1 shape
    ]), encoding="utf-8")
    with pytest.raises(ReferenceRegistryError, match="reviewed reason"):
        unresolved_allowlist(path)


def test_a_stale_allow_list_entry_fails_the_guard():
    nothing_unresolved = AuditMetaDiscovery(frozenset(), frozenset(), frozenset(), ())
    with pytest.raises(ReferenceRegistryError, match="Stale unresolved audit allow-list entries"):
        validate_audit_meta_references(discovery=nothing_unresolved)


@pytest.mark.parametrize(("action", "path", "model"), [
    ("booking.created", "booking_id", "bookings.Booking"),
    ("machine_service.submitted", "request_id", "machines.MachineServiceRequest"),
    ("membership.approved", "role_id", "makerspaces.MakerspaceRole"),
    ("request.returned", "items[].item_id", "hardware_requests.HardwareRequestItem"),
    ("finance.event_payout.recorded", "entry_id", "payments.EventPayoutEntry"),
    ("event.collaboration_accepted", "event_id", "events.Event"),
])
def test_ids_written_by_formerly_unreadable_audit_calls_are_declared_remaps(action, path, model):
    reference = AUDIT_META_REFERENCES[(action, path)]
    assert (reference.disposition, reference.target_model_label) == (AuditReferenceDisposition.REMAP, model)


def test_a_document_id_deleted_by_its_own_audit_call_stays_source_provenance():
    # line-migration-01-r3 F2: the row is gone at export, so a REMAP would only add an unresolved marker.
    for action in ("warranty.document_removed", "machine.document_removed"):
        reference = AUDIT_META_REFERENCES[(action, "document_id")]
        assert reference.disposition is AuditReferenceDisposition.SOURCE_LOCAL_SNAPSHOT, action
    added = AUDIT_META_REFERENCES[("warranty.document_added", "document_id")]
    assert (added.disposition, added.target_model_label) == (AuditReferenceDisposition.REMAP, "warranty.WarrantyDocument")


def test_import_rewrites_a_wrapper_written_booking_id():
    pk_map = Mock(lookup=Mock(side_effect=lambda model, value: {41: 9041}[value]))
    meta = _remap_audit_dict("booking.created", {"booking_id": 41, "status": "pending"}, pk_map, "")
    assert meta == {"booking_id": 9041, "status": "pending"}


# ---------------------------------------------------------------- F2 (database-free)


def test_a_superseded_export_attempt_does_nothing(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = str(tmp_path)
    current, stale = uuid.uuid4(), uuid.uuid4()
    move = SimpleNamespace(pk=uuid.uuid4(), status=SelfHostMoveRequest.Status.EXPORTING, export_attempt=current)
    rows = Mock()
    rows.select_related.return_value.filter.return_value.first.return_value = move
    monkeypatch.setattr(SelfHostMoveRequest, "objects", rows)
    approve, build, finish = Mock(), Mock(), Mock()
    monkeypatch.setattr(admission, "approve_closure", approve)
    monkeypatch.setattr(archive_envelope, "build_tenant_migration_archive", build)
    monkeypatch.setattr(selfhost_move, "_finish", finish)

    assert selfhost_move.run_export(move.pk, age_recipient(2), 7, str(stale)) is move
    approve.assert_not_called()
    build.assert_not_called()
    finish.assert_not_called()
    assert not (tmp_path / "selfhost-moves").exists()


def test_the_export_and_the_interrupted_sweep_name_one_output_path(settings, tmp_path):
    from apps.tenant_migration import selfhost_move_recovery

    settings.BACKUP_OPS_DIR = str(tmp_path)
    move_id, attempt = uuid.uuid4(), uuid.uuid4()
    assert selfhost_move.export_output_path(move_id, attempt) == tmp_path / "selfhost-moves" / f"{move_id}-{attempt}.tar.age"
    assert selfhost_move.export_output_path(move_id, None) == tmp_path / "selfhost-moves" / f"{move_id}.tar.age"
    assert selfhost_move_recovery.export_output_path is selfhost_move.export_output_path


# ---------------------------------------------------------------- F2 (PostgreSQL)


@pytest.fixture
def move_world(settings, monkeypatch, tmp_path, source_ready):  # noqa: F811
    from apps.accounts import pii_access
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration import selfhost_move_notifications
    from tests.tenant_migration.protocol_helpers import superadmin

    settings.BACKUP_OPS_DIR = str(tmp_path)
    settings.BACKUP_AGE_RECIPIENT = age_recipient(1)
    monkeypatch.setattr(platform_key_rotation, "retired", lambda kind: set())
    monkeypatch.setattr(selfhost_move_notifications, "notify_status", lambda move: None)
    monkeypatch.setattr(selfhost_move, "_dispatch", lambda *args: None)
    space = Makerspace.objects.create(name="Moving", slug=f"moving-{uuid.uuid4().hex[:8]}")
    actor = superadmin(f"move-root-{uuid.uuid4().hex[:6]}")
    pii_access.open_grant(actor, space, "Exporting the space for its move")
    return SimpleNamespace(actor=actor, space=space, tmp=tmp_path)


def _age(move, hours):
    SelfHostMoveRequest.objects.filter(pk=move.pk).update(updated_at=timezone.now() - timedelta(hours=hours))


@pytest.mark.django_db
def test_an_interrupted_export_is_failed_by_the_sweep_and_can_be_run_again(
        move_world, django_capture_on_commit_callbacks):
    from apps.audit.models import AuditLog
    from apps.tenant_migration.selfhost_move_recovery import fail_interrupted_selfhost_move_exports

    move = SelfHostMoveRequest.objects.create(makerspace=move_world.space, status="exporting",
                                              export_attempt=uuid.uuid4())
    other_space = type(move_world.space).objects.create(name="Fresh", slug=f"fresh-{uuid.uuid4().hex[:8]}")
    fresh = SelfHostMoveRequest.objects.create(makerspace=other_space, status="exporting",  # still within the lease
                                               export_attempt=uuid.uuid4())
    _age(move, 3)
    # line-migration-01-r3 F1: the dead attempt's archive (partial or whole) must not outlive the sweep.
    dead = selfhost_move.export_output_path(move.pk, move.export_attempt)
    running = selfhost_move.export_output_path(fresh.pk, fresh.export_attempt)
    assert dead.parent == running.parent == move_world.tmp / "selfhost-moves"
    dead.parent.mkdir()
    dead.write_bytes(b"whole tenant, encrypted")
    running.write_bytes(b"another move's attempt")

    with django_capture_on_commit_callbacks(execute=True):
        assert fail_interrupted_selfhost_move_exports() == 1
    move.refresh_from_db()
    fresh.refresh_from_db()
    assert (move.status, move.failure_code) == ("failed", "export_interrupted")
    assert fresh.status == "exporting"
    assert not dead.exists() and running.read_bytes() == b"another move's attempt"
    assert AuditLog.objects.filter(action="selfhost_move.export_failed", target_id=str(move.pk),
                                   meta__failure_code="export_interrupted").count() == 1

    restarted = selfhost_move.start_export(move_world.actor, move, age_recipient(2))
    assert restarted.status == "exporting" and restarted.export_attempt not in (None, move.export_attempt)


@pytest.mark.django_db
def test_a_late_finish_of_a_swept_attempt_keeps_the_new_attempt_and_drops_its_file(move_world):
    from apps.tenant_migration.selfhost_move_recovery import fail_interrupted_selfhost_move_exports

    first = uuid.uuid4()
    move = SelfHostMoveRequest.objects.create(makerspace=move_world.space, status="exporting", export_attempt=first)
    _age(move, 3)
    fail_interrupted_selfhost_move_exports()
    second = selfhost_move.start_export(move_world.actor, move, age_recipient(2)).export_attempt
    late_file = move_world.tmp / f"{move.pk}-{first}.tar.age"
    late_file.write_bytes(b"old attempt")

    result = selfhost_move._finish(move.pk, move_world.actor, path=str(late_file), digest="d" * 64, attempt=first)

    move.refresh_from_db()
    assert (result.status, move.status, move.export_attempt, move.artifact_path) == (
        "exporting", "exporting", second, "")
    assert not late_file.exists()


@pytest.mark.django_db
def test_a_long_export_that_still_beats_is_not_failed_and_a_silent_one_is(move_world):
    from apps.tenant_migration.selfhost_move_heartbeat import beat
    from apps.tenant_migration.selfhost_move_recovery import fail_interrupted_selfhost_move_exports

    move = SelfHostMoveRequest.objects.create(makerspace=move_world.space, status="exporting",
                                              export_attempt=uuid.uuid4())
    _age(move, 3)
    assert beat(move.pk, move.export_attempt)
    assert fail_interrupted_selfhost_move_exports() == 0  # three hours old, and alive
    assert fail_interrupted_selfhost_move_exports(now=timezone.now() + timedelta(minutes=6)) == 1
