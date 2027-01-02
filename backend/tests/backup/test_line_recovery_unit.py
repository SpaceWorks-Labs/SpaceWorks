"""Database-free regressions from the line-recovery-01 implementation."""

from contextlib import nullcontext
import io
import json
from pathlib import Path
import re
import socket
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.backup import host_capability_socket, object_restore, offsite_client, outer_manifest, restore_diff
from apps.backup.build_errors import BackupBuildError
from apps.backup.managed import admission, operation_lock, release
from apps.backup.privileged_script_inventory import PRIVILEGED_SCRIPT_NAMES
from apps.backup.space_extract import _copy_objects
from apps.backup.space_restore_objects import validate_archive_objects
from apps.backup.space_restore_plan import SpaceArchive, SpaceRestoreError


def test_socket_read_timeout_and_hangup_leave_the_next_connection_usable(monkeypatch):
    server = host_capability_socket.CapabilitySocketServer(
        socket_path="test.sock", journal=Mock(), marker_path="marker",
        private_key_path="private", public_key_path="public",
    )
    monkeypatch.setattr(server, "_peer_credentials", lambda _: (123, server.expected_peer_uid, 1))
    quiet = Mock()
    quiet.recv.side_effect = socket.timeout()
    quiet.sendall.side_effect = BrokenPipeError()

    server.handle_connection(quiet)

    assert 0 < quiet.settimeout.call_args_list[0].args[0] <= 5
    quiet.sendall.assert_called_once()
    next_client = Mock()
    next_client.recv.return_value = b"not-json\n"
    server.handle_connection(next_client)
    assert json.loads(next_client.sendall.call_args.args[0]) == {
        "ok": False, "error": "Capability socket request is malformed.",
    }
    server.journal.consume.assert_not_called()


def test_managed_lock_releases_and_propagates_the_body_exception(monkeypatch):
    from apps.backup import operation_lock as host_lock

    monkeypatch.setattr(host_lock, "OperationLockUnavailable", RuntimeError)
    cursor = Mock()
    cursor.fetchone.side_effect = [(123, True), (True,)]
    database = SimpleNamespace(cursor=lambda: nullcontext(cursor))
    monkeypatch.setattr(operation_lock, "database_spec", lambda *args, **kwargs: object())
    monkeypatch.setattr(operation_lock, "connect_database", lambda _: nullcontext(database))
    monkeypatch.setattr(operation_lock, "TransactionGuard", lambda *_args: SimpleNamespace(assert_valid=Mock()))
    monkeypatch.setattr(admission, "assert_binding", Mock())
    monkeypatch.setattr(admission, "deployment_id", Mock())
    failure = ValueError("body failed")

    with pytest.raises(ValueError) as raised:
        with operation_lock.managed_operation_lock(environ={}):
            raise failure

    assert raised.value is failure
    assert "pg_advisory_unlock" in cursor.execute.call_args.args[0]


def test_oversized_offsite_body_stops_before_writing_over_budget():
    body = Mock()
    body.read.side_effect = [b"abcd", b"excess", AssertionError("read beyond overflow")]
    s3 = Mock()
    s3.get_object.return_value = {"Body": body}
    sink = io.BytesIO()

    with pytest.raises(offsite_client.OffsiteDestinationError) as raised:
        offsite_client.read_back(s3, "cold", "locator", expected_size=4, expected_sha256="x", sink=sink)

    assert raised.value.code == "digest_mismatch"
    assert body.read.call_count == 2
    assert sink.getvalue() == b"abcd"
    body.close.assert_called_once()


@pytest.mark.parametrize("tables", [(None, "identity"), ("recovery", None)])
def test_adoption_reports_missing_recovery_tables(tables):
    cursor = Mock()
    cursor.fetchone.side_effect = [("migrations",), tables]

    with pytest.raises(admission.ManagedAdmissionError, match="Upgrade the existing installation") as raised:
        release._existing(cursor, adopt=True)

    assert raised.value.code == "managed_admission_refused"
    assert "to_regclass" in cursor.execute.call_args.args[0]


def test_reconcile_ignores_only_an_unterminated_torn_tail(tmp_path, monkeypatch):
    row = {"effect": "rollback_intent", "row_id": "1", "absent": True,
           "bucket_kind": "private", "source_key": "missing"}
    path = tmp_path / "rollback.jsonl"
    write_row = Mock()
    monkeypatch.setattr(object_restore.RestoreRollbackObject.objects, "update_or_create", write_row)
    restore = object()
    path.write_bytes(json.dumps(row).encode() + b'\n{"effect":"rep')

    assert object_restore.reconcile_rollback_journal(restore, path) == 1
    assert write_row.call_args.kwargs["source_key"] == "missing"
    assert write_row.call_args.kwargs["defaults"]["source_was_absent"] is True
    path.write_bytes(b'{"effect":"rep\n' + json.dumps(row).encode() + b"\n")
    with pytest.raises(json.JSONDecodeError):
        object_restore.reconcile_rollback_journal(restore, path)


@pytest.mark.parametrize(("table", "count", "reason"), [
    ("audit_auditlog", 2, "noisy_table"),
    ("inventory_inventoryitem", 5_001, "too_large"),
    ("django_session", 2, "credential_data"),
])
def test_restore_diff_omits_row_samples_for_large_noisy_or_sensitive_tables(table, count, reason, monkeypatch):
    live, archive = object(), object()
    monkeypatch.setattr(restore_diff, "_table_summary", lambda *_: {"row_count": count, "content_hash": "x"})
    descent = Mock(side_effect=AssertionError("row descent"))
    monkeypatch.setattr(restore_diff, "_row_descent", descent)

    result = restore_diff._compare_table(live, archive, table, {table}, set(), 10)

    assert result["row_diff"] == {"skipped": reason}
    assert result["live"]["row_count"] == count
    if reason == "credential_data":
        assert result["live"]["content_hash"] is None
    descent.assert_not_called()


def test_legacy_restore_report_cannot_serialize_a_session_bearer():
    table = {"table": "django_session", "live": {"row_count": 1}, "archive": {"row_count": 0},
             "row_diff": {"identity": ["session_key"], "removed_keys": [["session-bearer"]]}}
    cleaned = restore_diff.sanitize_restore_diff({"tables": [table]})
    assert cleaned["tables"][0]["row_diff"] == {"skipped": "credential_data"}
    assert "session-bearer" not in json.dumps(cleaned)


def test_required_encrypted_fields_are_omitted_from_readable_exports():
    from apps.data_export.fields import FIELDS
    from apps.data_export.types import Fidelity, Omitted
    from apps.encryption.mandatory_fields import mandatory_fields

    exposed = [
        (field.model_label, field.field_name)
        for field in mandatory_fields()
        if (key := (Fidelity.REDACTED, field.model_label, field.field_name)) in FIELDS
        and not isinstance(FIELDS[key], Omitted)
    ]
    assert exposed == []


def test_installed_privileged_scripts_cover_referenced_helpers():
    root = Path(__file__).resolve().parents[3] / "scripts"
    names = set(PRIVILEGED_SCRIPT_NAMES)
    by_basename = {}
    for path in root.rglob("*"):
        if path.suffix in {".sh", ".py", ".sql"} and path.is_file():
            by_basename.setdefault(path.name, set()).add(path.relative_to(root).as_posix())
    missing = set()
    for source in names:
        body = (root / source).read_text(encoding="utf-8")
        for name in re.findall(r"(?<![\w.-])([\w.-]+\.(?:sh|py|sql))(?![\w.-])", body):
            missing.update((source, path) for path in by_basename.get(name, set()) - names)
    assert not missing


# Functions that read the platform key without encrypting to it here (decision 2056 allow-list).
PLATFORM_KEY_READS = {
    ("tenant_migration/tenant_dump_recipients.py", "one_shot_tenant_recipients"):
        "comparison only: refuses a tenant key that is the platform key",
    ("tenant_migration/tenant_dump_recipients.py", "_platform_recipient"):
        "canonicalises it for recipient_sets, which calls assert_not_retired before using it",
    ("makerspaces/management/commands/setup_instance.py", "switch_backups_on"):
        "presence only: a first install switches the nightly backup on when a key is set",
}


def _constructs_platform_recipient(node):
    import ast

    if isinstance(node, ast.Attribute) and node.attr == "BACKUP_AGE_RECIPIENT":
        return True
    if not isinstance(node, ast.Call):
        return False
    name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
    return name == "platform_recipient" or (name == "getattr" and any(
        isinstance(arg, ast.Constant) and arg.value == "BACKUP_AGE_RECIPIENT" for arg in node.args))


def _checks_retired_keys(function):
    import ast

    return any(
        isinstance(node, ast.Call)
        and (getattr(node.func, "attr", None) or getattr(node.func, "id", None)) in {"assert_not_retired", "selection_for"}
        for node in ast.walk(function)
    )


def platform_recipient_sites_without_retired_check(apps_root):
    import ast

    unguarded, allowed = [], set()
    for path in sorted(apps_root.rglob("*.py")):
        if path.name == "age_recipients.py" or "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        relative = path.relative_to(apps_root).as_posix()
        inside = set()
        for function in ast.walk(tree):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            sites = [node for node in ast.walk(function) if _constructs_platform_recipient(node)]
            inside.update(map(id, sites))
            if not sites or _checks_retired_keys(function):
                continue
            if (relative, function.name) in PLATFORM_KEY_READS:
                allowed.add((relative, function.name))
            else:
                unguarded.append((relative, function.name, sites[0].lineno))
        unguarded += [(relative, "<module>", node.lineno) for node in ast.walk(tree)
                      if _constructs_platform_recipient(node) and id(node) not in inside]
    return unguarded, allowed


def test_platform_recipient_construction_calls_stay_behind_selection():
    """Every producer that builds the platform recipient refuses a retired key (decision 2056), across apps/."""
    apps_root = Path(__file__).resolve().parents[2] / "apps"
    unguarded, allowed = platform_recipient_sites_without_retired_check(apps_root)
    assert unguarded == []
    assert allowed == set(PLATFORM_KEY_READS), "stale allow-list entry"


def test_platform_recipient_walk_flags_a_producer_without_the_retired_check(tmp_path):
    (tmp_path / "producer.py").write_text(
        "from django.conf import settings\n\n"
        "def encrypt(path):\n    return [settings.BACKUP_AGE_RECIPIENT, path]\n\n"
        "def guarded():\n    selected = platform_recipient()\n    assert_not_retired([selected])\n",
        encoding="utf-8",
    )
    assert platform_recipient_sites_without_retired_check(tmp_path) == ([("producer.py", "encrypt", 4)], set())


def test_extract_refuses_object_path_outside_bucket_directory(tmp_path):
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    item = {"bucket_kind": "private", "key": "../../manifest.json"}
    manifest = {"storage": {"objects": [item]}}

    with pytest.raises(SpaceRestoreError) as raised:
        _copy_objects(tmp_path, manifest, {"private": {item["key"]}}, tmp_path / "out" / "objects")

    assert raised.value.code == "archive_unreadable"


def test_space_archive_cannot_supply_an_object_with_no_archived_row(tmp_path):
    manifest = {"scope": "makerspace", "makerspace_id": 7, "storage": {
        "objects": [{"bucket_kind": "private", "key": "other-tenant/object"}],
    }}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(SpaceRestoreError, match="matching archived row") as raised:
        validate_archive_objects(SpaceArchive(tmp_path))
    assert raised.value.code == "archive_unreadable"


def test_mistyped_outer_signature_is_a_backup_build_error(monkeypatch):
    monkeypatch.setattr(outer_manifest, "_public_key", lambda: b"test")
    monkeypatch.setattr(outer_manifest, "fingerprint_public_key", lambda _: "fingerprint")
    monkeypatch.setattr(outer_manifest, "validate_unsigned_manifest", Mock())
    manifest = {"main_component": {}, "archive_signature": {
        "algorithm": "ed25519", "signer_fingerprint": "fingerprint", "value": 123,
    }}
    with pytest.raises(BackupBuildError, match="signature is invalid"):
        outer_manifest.verify_outer_manifest(manifest)
