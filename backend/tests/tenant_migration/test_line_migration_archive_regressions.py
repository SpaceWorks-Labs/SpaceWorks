import csv
import io
import json
import os
import tarfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError

from apps.data_export import archive as export_archive
from apps.data_export.errors import ExportIntegrityError
from apps.data_export.types import Fidelity
from apps.tenant_migration import import_staging, services_export_job
from apps.tenant_migration.archive_stream import PORTABLE_DATASETS, PortableArchive
from apps.tenant_migration.audit_reference_guards import discover_audit_meta_references, validate_audit_meta_references
from apps.tenant_migration.audit_references_meta_core import R, _merge_references
from apps.tenant_migration.cloud_portable import prepare_source_restore
from apps.tenant_migration.credential_block import BLOCK_PATH, CREDENTIAL_FIELD, CREDENTIAL_TABLE, read_credential_block
from apps.tenant_migration.gate_locks import try_acquire_exclusive
from apps.tenant_migration.host_credential_delivery import CredentialDeliveryStore
from apps.tenant_migration.import_keys import install_carried_deks, install_streamed_deks
from apps.tenant_migration.insertion_errors import ArchiveFormatError, PrimaryKeyMapUnavailable
from apps.tenant_migration.reference_guards import ReferenceRegistryError
from apps.tenant_migration.semantic_remap import AUDIT_META_REFERENCES, _remap_audit_dict
from apps.tenant_migration.serializers import ImportRunSerializer
from apps.tenant_migration.views_common import protocol_error
from config.cloud_database.scratch import ScratchUnavailable


@pytest.fixture
def archive_csv(tmp_path, monkeypatch):
    path = "assets.csv"
    monkeypatch.setitem(PORTABLE_DATASETS, "test.Asset", SimpleNamespace(
        path=path, columns=[SimpleNamespace(name="id"), SimpleNamespace(name="description")],
    ))
    return tmp_path / path, PortableArchive(tmp_path)


def test_portable_csv_reads_large_fields(archive_csv):
    path, archive = archive_csv
    value = "é" * 200_000
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows([("id", "description"), ("7", value)])
    assert list(archive.raw_rows("test.Asset")) == [{"id": "7", "description": value}]


@pytest.mark.parametrize("row, error", [
    ("7", "wrong number of columns"),
    ("7,description,extra", "wrong number of columns"),
    ('7,"unterminated', "Invalid archive CSV"),
])
def test_portable_csv_reports_bad_row(archive_csv, row, error):
    path, archive = archive_csv
    path.write_text(f"id,description\n{row}\n", encoding="utf-8")
    with pytest.raises(ArchiveFormatError, match=rf"{error}.*assets\.csv:2"):
        list(archive.raw_rows("test.Asset"))


def test_portable_export_refuses_a_cell_the_reader_cannot_read(monkeypatch):
    from apps.accounts.models import User
    from apps.data_export.types import Emitted

    dataset = SimpleNamespace(model="accounts.User", path="global/users.csv",
                              fidelity=Fidelity.PORTABLE, columns=[
        SimpleNamespace(name="username", sources=("username",), disposition=Emitted()),
    ])
    monkeypatch.setattr(export_archive, "MAX_PORTABLE_CSV_FIELD_CHARS", 8)
    with pytest.raises(ExportIntegrityError, match="global/users.csv:username"):
        export_archive.project_row(dataset, User(pk=2, username="oversized"), set())


def test_accepted_audit_item_ids_match_the_remapped_quantity_keys():
    for field in ("item_id", "product_id"):
        rule = AUDIT_META_REFERENCES["request.accepted", f"items[].{field}"]
        assert rule.disposition is R and rule.accepts_legacy_source_id
    pk_map = SimpleNamespace(lookup=lambda _model, value: int(value) * 10)
    assert _remap_audit_dict("request.accepted", {
        "accepted": {"5": 2}, "items": [{"item_id": 5, "product_id": 9}],
    }, pk_map, "") == {"accepted": {"50": 2}, "items": [{"item_id": 50, "product_id": 90}]}


def test_audit_registry_rejects_even_identical_duplicate_edges():
    registry = validate_audit_meta_references()
    assert ("event.stage_form.published", "stage_form_id") in registry.id_paths
    edge = ("request.accepted", "items[].item_id")
    part = {edge: AUDIT_META_REFERENCES[edge]}
    with pytest.raises(ValueError, match="Duplicate audit meta reference declarations"):
        _merge_references(part, part)


def test_new_unresolved_wrapper_call_fails_guard(tmp_path):
    (tmp_path / "producer.py").write_text("ctx.audit(action, row, record_id=row.pk)\n", encoding="utf-8")
    with pytest.raises(ReferenceRegistryError, match=r"producer.py:1 .*dynamic context action"):
        validate_audit_meta_references(discovery=discover_audit_meta_references(tmp_path))


def test_deleted_card_template_reference_stays_inert():
    pk_map = Mock()
    pk_map.lookup.side_effect = PrimaryKeyMapUnavailable("CardTemplate was deleted.")
    assert _remap_audit_dict("card_template.deleted", {"template_id": 17}, pk_map, "") == {
        "template_id": {"unresolved_source_id": 17},
    }
    assert _remap_audit_dict("event.ticket_type_changed", {"ticket_type_id": 18}, pk_map, "") == {
        "ticket_type_id": {"unresolved_source_id": 18},
    }


def test_stage_form_publication_ids_remap():
    pk_map = SimpleNamespace(lookup=lambda _model, value: value + 100)
    assert _remap_audit_dict("event.stage_form.published", {
        "stage_form_id": 4, "revision_id": 11,
    }, pk_map, "") == {"stage_form_id": 104, "revision_id": 111}


def test_django_ready_does_not_execute_scratch_sweeps(monkeypatch):
    from django.apps import apps
    from apps.tenant_migration import tenant_dump_database_cleanup, tenant_dump_staging

    database, staging = Mock(), Mock()
    monkeypatch.setattr(tenant_dump_database_cleanup, "sweep_stale_databases", database)
    monkeypatch.setattr(tenant_dump_staging, "sweep_stale_staging", staging)
    apps.get_app_config("tenant_migration").ready()
    database.assert_not_called()
    staging.assert_not_called()


def test_source_restore_refuses_default_database_without_opening_a_cursor():
    with pytest.raises(ScratchUnavailable, match="allocated scratch database"):
        prepare_source_restore("default")


def test_external_reference_to_removed_model_keeps_inert_provenance(monkeypatch):
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration import external_materialization

    record = {
        "source_model_label": "inventory.InventoryAsset",
        "source_object_id": "5", "field_name": "product",
        "target_model_label": "removedapp.Gone", "target_object_id": "8",
        "snapshot": {},
    }
    archive = SimpleNamespace(json_lines=lambda _name: iter((record,)))
    monkeypatch.setattr(external_materialization, "validate_snapshot", Mock())
    bulk = Mock()
    monkeypatch.setattr(external_materialization.ExternalTenantReference.objects, "bulk_create", bulk)
    assert external_materialization.materialize_external_references(
        archive, SimpleNamespace(source_archive_digest="a" * 64), Makerspace(pk=3), Mock(),
    ) == 1
    [stored] = bulk.call_args.args[0]
    assert (stored.source_object_id, stored.target_model_label, stored.target_object_id) == ("5", "", "")
    del record["target_object_id"]
    with pytest.raises(ArchiveFormatError, match="target_object_id"):
        external_materialization.materialize_external_references(
            archive, SimpleNamespace(source_archive_digest="a" * 64), Makerspace(pk=3), Mock(),
        )


def test_equipment_receipt_reports_the_missing_column():
    from apps.inventory.models import EquipmentProposalReceipt
    from apps.tenant_migration.equipment_intent_preinsert import rebind_receipt_before_insert

    with pytest.raises(ArchiveFormatError, match="field id"):
        rebind_receipt_before_insert(
            EquipmentProposalReceipt, {}, source={}, row={}, job=None, target=None,
            deks={}, pk_map=None, references=None, creator_unavailable=False,
        )


def test_anonymous_view_catalogue_declares_passkey_views_once():
    import ast
    from collections import Counter
    from pathlib import Path
    from apps.tenant_migration import gate_policy_http

    tree = ast.parse(Path(gate_policy_http.__file__).read_text(encoding="utf-8"))
    declaration = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "HTTP_ANONYMOUS_EXEMPTIONS"
                               for target in node.targets))
    keys = [node.value for node in declaration.keys if isinstance(node, ast.Constant)]
    for key, value in zip(declaration.keys, declaration.values):
        if key is None:
            keys.extend(eval(compile(ast.Expression(value), "<catalog>", "eval"), {"__builtins__": {}}))
    assert all(count == 1 for count in Counter(keys).values())


def test_exclusive_try_lock_refuses_autocommit():
    with pytest.raises(RuntimeError, match="require an atomic transaction"):
        try_acquire_exclusive(1)


def test_acknowledgement_retry_removes_secret_left_by_interrupted_ack(tmp_path, monkeypatch):
    from apps.tenant_migration import host_credential_delivery

    store = CredentialDeliveryStore(tmp_path, require_root_owned=False)
    if os.name == "nt":
        monkeypatch.setattr(host_credential_delivery, "write_private_file_fsynced",
                            lambda path, data, **kwargs: path.write_text(data, encoding="utf-8"))
        monkeypatch.setattr(host_credential_delivery, "unlink_private_file_fsynced",
                            lambda path: path.unlink(missing_ok=True))
        monkeypatch.setattr(store, "_read", lambda path: json.loads(path.read_text(encoding="utf-8")))
    provenance = "a" * 64
    store.get_or_prepare(provenance=provenance, kind="api_client", target="source-ref",
                         secret_factory=lambda: "fixture-credential")
    with monkeypatch.context() as patch:
        patch.setattr(host_credential_delivery, "unlink_private_file_fsynced", Mock(side_effect=OSError("interrupt")))
        with pytest.raises(OSError, match="interrupt"):
            store.acknowledge(provenance, host_principal="first")
    assert (tmp_path / f"{provenance}.secret.json").exists()
    assert store.acknowledge(provenance, host_principal="retry")["acknowledged_by"] == "first"
    assert not (tmp_path / f"{provenance}.secret.json").exists()


def test_tar_trailing_payload_is_bounded(tmp_path, settings, monkeypatch):
    from apps.operations.cloud_jobs import admission

    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w"):
        pass
    data.write(b"\0" * (1024 * 1024 + tarfile.RECORDSIZE))
    data.seek(0)
    settings.TENANT_MIGRATION_AGE_IDENTITY_FILE = "identity"
    process = Mock(stdout=data)
    process.poll.return_value = None
    process.wait.return_value = 0
    monkeypatch.setattr(admission, "assert_ciphertext", Mock())
    monkeypatch.setattr(admission, "assert_archive", Mock())
    monkeypatch.setattr(import_staging, "_require_binary", Mock())
    monkeypatch.setattr(import_staging.subprocess, "Popen", Mock(return_value=process))
    with pytest.raises(ArchiveFormatError, match="too much trailing data"):
        with import_staging.decrypted_archive(tmp_path / "archive.age", require_carried_keys=False):
            pytest.fail("Trailing data must be rejected before the archive is yielded.")
    process.kill.assert_called_once()


@pytest.mark.parametrize("record", [{}, {"version": None}, {"version": "not-an-integer"}])
def test_both_carried_key_installers_refuse_invalid_versions(monkeypatch, record):
    from apps.encryption import services

    monkeypatch.setattr(services, "configured_broker", Mock())
    space = SimpleNamespace(pk=3)
    with pytest.raises(ArchiveFormatError, match="carried DEK version"):
        install_carried_deks(space, [record])
    with pytest.raises(ArchiveFormatError, match="carried DEK version"):
        install_streamed_deks(space, [record], preserved_makerspace_id=3)


def test_missing_credential_key_is_reported_without_key_material(tmp_path):
    from apps.encryption.crypto import encrypt

    path = tmp_path / BLOCK_PATH
    path.parent.mkdir()
    envelope = encrypt(b"{}", b"x" * 32, key_version=3, makerspace_id=21,
                       table=CREDENTIAL_TABLE, pk=7, field=CREDENTIAL_FIELD)
    path.write_text(json.dumps({"version": 1, "entries": [
        {"source_user_id": "7", "envelope": envelope},
    ]}), encoding="utf-8")
    with pytest.raises(ArchiveFormatError, match="Invalid credential envelope for source user 7"):
        read_credential_block(PortableArchive(tmp_path), 21, {})


@pytest.mark.parametrize("override", [{"slug": "x" * 80}, {"slug": "Bad Slug"}, {"name": 5}])
def test_import_identity_rejects_invalid_override(override):
    serializer = ImportRunSerializer(data={"target_identity": override})
    assert serializer.is_valid() is False
    assert serializer.errors["target_identity"][0].code == "invalid"


@pytest.mark.parametrize("recipient", ["age1" + "q" * 20, "age-plugin-" + "a" * 20])
def test_recipient_refusal_has_the_typed_bad_request_shape(recipient):
    with pytest.raises(ValidationError) as caught:
        services_export_job.create_migration_export_job(
            actor=SimpleNamespace(is_superuser=True), makerspace=None, approval=None,
            target_age_recipient=recipient,
        )
    assert caught.value.code == "recipient_key_invalid"
    response = protocol_error(caught.value)
    assert response.status_code == 400
    assert response.data["code"] == "recipient_key_invalid"


def test_unprivileged_cli_import_creates_no_copy(tmp_path, settings):
    from apps.tenant_migration.selfhost_move_import import import_selfhost_move

    archive = tmp_path / "source.age"
    archive.write_bytes(b"archive")
    settings.BACKUP_OPS_DIR = tmp_path
    with pytest.raises(ValidationError, match="Superadmin access is required"):
        import_selfhost_move(None, archive, "0" * 64)
    assert not (tmp_path / "tenant-imports").exists()


def test_cli_import_cleans_up_copy_if_admission_refuses(tmp_path, settings, monkeypatch):
    from apps.tenant_migration import selfhost_move_import, services_import_job, services_import_staging
    from apps.tenant_migration.selfhost_move_import import import_selfhost_move

    archive = tmp_path / "source.age"
    archive.write_bytes(b"archive")
    settings.BACKUP_OPS_DIR = tmp_path
    monkeypatch.setattr(services_import_job, "_require_superadmin", Mock())
    monkeypatch.setattr(selfhost_move_import, "refuse_aborted_archive", Mock())
    monkeypatch.setattr(selfhost_move_import, "refuse_second_copy", Mock())

    def refuse(*, archive_path, **kwargs):
        assert archive_path.read_bytes() == b"archive"
        if os.name != "nt":
            assert archive_path.stat().st_mode & 0o777 == 0o600
        raise ValueError("admission refused")

    monkeypatch.setattr(services_import_staging, "accept_import_upload", refuse)
    with pytest.raises(ValueError, match="admission refused"):
        import_selfhost_move(object(), archive, "0" * 64)
    assert list((tmp_path / "tenant-imports").iterdir()) == []


def test_cli_export_removes_partial_output_on_copy_failure(tmp_path, monkeypatch):
    from django.core.management.base import CommandError
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration import services_import_job, tenant_dump_capture, tenant_dump_derivation, tenant_dump_publication
    from apps.tenant_migration.management.commands import export_portable_tenant_dump as command

    artifact = tmp_path / "artifact.age"
    artifact.write_bytes(b"fixture")
    output = tmp_path / "output.age"
    monkeypatch.setattr(User.objects, "get", Mock())
    monkeypatch.setattr(Makerspace.objects, "get", Mock())
    monkeypatch.setattr(services_import_job, "_require_superadmin", Mock())
    monkeypatch.setattr(tenant_dump_capture, "request_tenant_dump_capture", Mock())
    monkeypatch.setattr(tenant_dump_capture, "capture_tenant_dump_source", Mock())
    monkeypatch.setattr(tenant_dump_derivation, "derive_tenant_dump", Mock(return_value=(artifact, {})))
    monkeypatch.setattr(tenant_dump_publication, "register_unpublished_artifact", Mock())

    def interrupted(_source, destination, _size):
        destination.write(b"x")
        raise OSError("copy interrupted")

    monkeypatch.setattr(command.shutil, "copyfileobj", interrupted)
    with pytest.raises(CommandError, match="Portable export refused"):
        command.Command().handle(makerspace="source", actor_id=1, output=output, recipients=["key"])
    assert not output.exists()


def test_available_migration_export_already_has_its_digest(tmp_path, monkeypatch):
    module = services_export_job
    job = SimpleNamespace(pk=7, makerspace_id=9, makerspace=object(), requested_by=object(), object_key="archive")
    migration = SimpleNamespace(disclosure_approval=object(), target_age_recipient="key")
    archive = tmp_path / "test.age"
    archive.write_bytes(b"archive")
    order = Mock()
    rows = module.TenantMigrationExportJob.objects
    monkeypatch.setattr(rows, "select_related", Mock(return_value=SimpleNamespace(get=Mock(return_value=migration))))
    monkeypatch.setattr(rows, "filter", Mock(return_value=SimpleNamespace(update=order.digest)))
    monkeypatch.setattr(module.DataExportJob.objects, "filter", Mock(return_value=SimpleNamespace(first=lambda: job)))
    monkeypatch.setattr(module, "build_tenant_migration_archive", Mock(return_value=(archive, {}, "a" * 64)))
    monkeypatch.setattr(module.storage, "upload_archive", Mock())
    monkeypatch.setattr(module.export_services, "_claim_job", Mock(return_value=job))
    monkeypatch.setattr(module.export_services, "_finalize_job", order.finalize)
    assert module.run_migration_export_job(7) is job
    from unittest.mock import call
    assert order.mock_calls == [call.digest(archive_digest="a" * 64), call.finalize(7, {}, 7)]
