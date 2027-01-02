import io
import json
from datetime import datetime, timezone
from types import MappingProxyType, SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from django.core import signing

from apps.backup.build_errors import BackupBuildError
from apps.tenant_migration import (
    admin_selfhost_move, admission, archive_envelope, archive_stream, semantic_remap,
    tenant_dump_derivation_manifest, tenant_dump_staging, verification,
    views_cutover, views_selfhost_moves_platform,
)
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest


def test_legacy_archive_checks_all_actual_recipients_before_invoking_age(monkeypatch, tmp_path):
    key_check = Mock(side_effect=BackupBuildError("retired test key"))
    require_binary = Mock()
    monkeypatch.setattr(archive_envelope, "assert_not_retired", key_check)
    monkeypatch.setattr(archive_envelope, "_require_binary", require_binary)
    with pytest.raises(archive_envelope.MigrationArchiveError, match="retired test key"):
        archive_envelope.build_tenant_migration_archive(
            object(), tmp_path / "archive.age", recipient=["target-key", "retired-key"],
        )
    recipients = key_check.call_args.args[0]
    assert [item["public_recipient"] for item in recipients] == ["target-key", "retired-key"]
    require_binary.assert_not_called()


def test_derivation_manifest_serializes_an_immutable_operator_mapping(monkeypatch):
    when = datetime.now(timezone.utc)
    capture = SimpleNamespace(
        pk=1, source_deployment_identity={}, source_makerspace_id=1, source_makerspace_slug="space",
        requested_by_id=2, gate_owner_id=3, gate_fencing_token=1, tenant_recipients=[],
        database_snapshot_at=when, source_postgres_major=16, source_encryption_mode="scoped",
        catalog_digest="digest", capture_completed_at=when, database_image_sha256="hash",
        object_ledger_sha256="hash",
    )
    projection = SimpleNamespace(
        machine_operator_manifest=(MappingProxyType({"membership_id": 42}),),
        user_closure=SimpleNamespace(manifest=lambda: {}), cross_tenant_lost_edges=(),
        left_behind=MappingProxyType({"invitation_requests": 3}),
    )
    monkeypatch.setattr(tenant_dump_derivation_manifest, "manifest_key_inventory", lambda _: [])
    manifest = tenant_dump_derivation_manifest._manifest(
        capture, SimpleNamespace(mapped_raw_sha256="hash", sequence_state={}), [], projection, "policy",
        pii_mode="scoped", pii_findings=SimpleNamespace(as_manifest=lambda: {}),
        retained_keys=[], key_envelope=None,
    )
    assert json.loads(json.dumps(manifest))["machine_operator_manifest"] == [{"membership_id": 42}]
    assert manifest["left_behind"] == {"invitation_requests": 3}


@pytest.mark.parametrize("marker", [None, [], {"kind": "spaceworks-tenant-dump-capture-v1"}])
def test_staging_sweep_skips_invalid_marker_and_continues(monkeypatch, tmp_path, marker):
    staging = tenant_dump_staging
    monkeypatch.setattr(staging, "staging_base", lambda: tmp_path)
    invalid = tmp_path / "invalid"
    invalid.mkdir()
    (invalid / staging.MARKER).write_text(json.dumps(marker), encoding="utf-8")
    valid = staging.create_capture_root("valid")
    assert staging.sweep_stale_staging(now=10**10) == 1
    assert invalid.is_dir()
    assert not valid.exists()
    with pytest.raises(RuntimeError, match="staging ownership does not match"):
        staging.require_owned_root("invalid")


def test_audit_failure_closes_admin_download_stream(monkeypatch):
    handle = io.BytesIO(b"archive")
    move = SimpleNamespace(status=SelfHostMoveRequest.Status.EXPORTED, artifact_path="archive",
                           artifact_sha256="digest", makerspace=SimpleNamespace(slug="space"))
    monkeypatch.setattr(admin_selfhost_move, "open", Mock(return_value=handle), raising=False)
    monkeypatch.setattr(admin_selfhost_move.audit, "record", Mock(side_effect=RuntimeError("audit unavailable")))
    with pytest.raises(RuntimeError, match="audit unavailable"):
        admin_selfhost_move.SelfHostMoveRequestAdmin._download(None, SimpleNamespace(user=object()), move)
    assert handle.closed


def test_audit_failure_closes_platform_download_stream(monkeypatch):
    from apps.accounts.models import User

    views = views_selfhost_moves_platform
    handle = io.BytesIO(b"archive")
    move = SimpleNamespace(status=SelfHostMoveRequest.Status.EXPORTED, artifact_path="archive",
                           artifact_sha256="digest", makerspace=SimpleNamespace(slug="space"))
    monkeypatch.setattr(SelfHostMoveRequest.objects, "select_related",
                        Mock(return_value=SimpleNamespace(filter=Mock(return_value=Mock(first=lambda: move)))))
    monkeypatch.setattr(User.objects, "filter", Mock(return_value=Mock(first=lambda: SimpleNamespace(pk=1))))
    monkeypatch.setattr(signing, "loads", Mock(return_value={"a": 1, "m": "move", "d": "digest"}))
    monkeypatch.setattr(views, "claim_once", lambda *_: True)
    monkeypatch.setattr(views, "open", Mock(return_value=handle), raising=False)
    monkeypatch.setattr(views.audit, "record", Mock(side_effect=RuntimeError("audit unavailable")))
    with pytest.raises(RuntimeError, match="audit unavailable"):
        views.SelfHostMoveDownloadView().get(object(), "move", "token")
    assert handle.closed


@pytest.mark.parametrize("rows", [
    [{"user_id": 3}],
    [{"user_id": 3, "approved": "false"}],
    [{"user_id": 3, "approved": True}, {"user_id": 3, "approved": False}],
])
def test_malformed_internal_disclosure_decisions_fail_closed(rows):
    with pytest.raises(admission.ClosureAdmissionError) as error:
        admission._disclosure_decisions(rows)
    assert error.value.code == "closure_admission_failed"


def test_quiz_revision_key_follows_remapped_quiz(monkeypatch):
    quiz = object()
    monkeypatch.setattr(semantic_remap.apps, "get_model", Mock(return_value=quiz))
    pk_map = Mock()
    pk_map.lookup.return_value = 917
    assert semantic_remap.remap_quiz_form_key("quiz:4", pk_map) == "quiz:917"
    pk_map.lookup.assert_called_once_with(quiz, "4")
    pk_map.lookup.side_effect = PrimaryKeyMapUnavailable("deleted")
    assert semantic_remap.remap_quiz_form_key("quiz:4", pk_map) == "source:quiz:4"
    assert semantic_remap.remap_quiz_form_key("member-application", pk_map) == "member-application"


def test_staff_ids_are_accessible_without_reading_an_unrelated_dataset(monkeypatch, tmp_path):
    from apps.tenant_migration import portable_staff

    context = Mock(return_value=SimpleNamespace(staff_users={"42"}))
    monkeypatch.setattr(portable_staff, "StaffArchiveContext", context)
    archive = archive_stream.PortableArchive(tmp_path)
    assert archive.staff_user_ids == frozenset({"42"})
    assert archive.staff_user_ids == frozenset({"42"})
    context.assert_called_once_with(archive)


def test_reference_verification_batches_target_row_lookup():
    pk = SimpleNamespace(attname="id")
    model = SimpleNamespace(_meta=SimpleNamespace(label="example.Model", pk=pk), _base_manager=MagicMock())
    source = [{"id": n} for n in range(501)]
    archive = SimpleNamespace(rows=lambda label: iter(source))
    pk_map = SimpleNamespace(lookup=lambda _model, key: key + 1000)
    model._base_manager.filter.side_effect = lambda pk__in: SimpleNamespace(
        values=lambda *_: [{"pk": pk, "creator_id": None} for pk in pk__in],
    )
    observed = list(verification._reference_rows(archive, model, pk_map, ["creator_id"]))
    assert observed[0] == ({"id": 0}, {"pk": 1000, "creator_id": None})
    assert observed[-1] == ({"id": 500}, {"pk": 1500, "creator_id": None})
    assert [len(call.kwargs["pk__in"]) for call in model._base_manager.filter.call_args_list] == [500, 1]
