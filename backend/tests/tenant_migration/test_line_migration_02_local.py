from contextlib import contextmanager
from dataclasses import replace
from importlib import import_module
from inspect import Parameter, signature
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.apps import apps

from apps.tenant_migration import (
    task_gate,
    tenant_dump_database,
    tenant_dump_database_cleanup,
    tenant_dump_envelope,
    tenant_dump_outer_artifact,
    tenant_restore_scheduler,
)
from apps.tenant_migration.gate_policy import TASK_TENANT_RESOLVERS
from apps.tenant_migration.source_gate_guards import discover_tasks
from apps.tenant_migration.tenant_dump_errors import TenantDumpBuildError, TenantDumpTargetError
from apps.tenant_migration.tenant_dump_target import preflight_target_identity_input
from apps.tenant_migration.tenant_dump_user_rows import apply_user_closure
from apps.tenant_migration.tenant_restore_pointer import ExternalPointerAdapter
from apps.tenant_migration.tenant_restore_preflight import validate_static_preflight
from apps.tenant_migration.tenant_restore_types import TenantRestoreRefused
from config.celery import app as celery_app
from tests.tenant_migration.test_tenant_restore_preflight_d7 import valid_facts


def test_each_registered_resolver_uses_its_tasks_keyword_id(monkeypatch):
    tasks = {entry.target: entry for entry in discover_tasks()}
    every_row = Mock()
    monkeypatch.setattr(task_gate, "every_row", every_row)
    for name, resolver in TASK_TENANT_RESOLVERS.items():
        path = Path(tasks[name].path).with_suffix("")
        import_module(".".join(("apps", *path.parts)))
        run = celery_app.tasks[name].run
        label, position, field = resolver
        parameters = tuple(signature(run).parameters.values())
        id_parameter = parameters[position]
        assert id_parameter.kind is Parameter.POSITIONAL_OR_KEYWORD, name
        kwargs = {
            parameter.name: object()
            for parameter in parameters
            if parameter.default is Parameter.empty
            and parameter.kind in (Parameter.POSITIONAL_OR_KEYWORD, Parameter.KEYWORD_ONLY)
        }
        kwargs[id_parameter.name] = 123
        every_row.reset_mock()
        manager = every_row.return_value
        manager.filter.return_value.values_list.return_value.first.return_value = 456

        assert task_gate._resolve_makerspace_id(resolver, run, (), kwargs) == 456, name
        every_row.assert_called_once_with(apps.get_model(label))
        manager.filter.assert_called_once_with(pk=123)
        manager.filter.return_value.values_list.assert_called_once_with(field, flat=True)


def test_registered_task_refuses_an_unknown_keyword_before_dispatch(monkeypatch):
    class VariadicTask(task_gate.TenantGateTask):
        name = "test-unresolved-task"

        def run(self, run_id=None, **kwargs):
            pytest.fail("A tenant-resolved task ran without a resolved id parameter.")

    monkeypatch.setitem(
        TASK_TENANT_RESOLVERS, VariadicTask.name,
        ("audit.AuditVerificationRun", 0, "makerspace_id"),
    )

    with pytest.raises(TypeError, match="require a value for run_id"):
        VariadicTask()._call_scoped(record_id=123)


def test_scratch_sweep_skips_non_object_comment_and_continues(monkeypatch, settings):
    settings.TENANT_DUMP_STAGING_MAX_AGE_SECONDS = 10
    cursor = Mock()
    cursor.fetchall.return_value = [
        ("spaceworks_dump_1_a", "null"),
        ("spaceworks_dump_1_b", json.dumps({
            "kind": tenant_dump_database_cleanup.MARKER_KIND, "created_at": 1,
        })),
    ]

    @contextmanager
    def admin_connection(_database):
        yield SimpleNamespace(cursor=lambda: cursor_context())

    @contextmanager
    def cursor_context():
        yield cursor

    drop = Mock()
    monkeypatch.setattr(tenant_dump_database_cleanup, "_admin_connection", admin_connection)
    monkeypatch.setattr(tenant_dump_database_cleanup, "server_major", lambda: 16)
    monkeypatch.setattr(tenant_dump_database_cleanup, "client_binary", lambda name, _major: name)
    monkeypatch.setattr(tenant_dump_database, "_run", drop)

    assert tenant_dump_database_cleanup.sweep_stale_databases(now=100) == 1
    drop.assert_called_once_with(
        ["dropdb", "--if-exists", "spaceworks_dump_1_b"],
        database=getattr(settings, "TENANT_DUMP_SCRATCH_DATABASE", settings.DATABASES["default"]),
    )


@pytest.mark.parametrize("manifest", [[], None])
def test_target_preflight_refuses_non_object_manifest(manifest):
    with pytest.raises(TenantDumpTargetError) as refused:
        preflight_target_identity_input(manifest, ())

    assert refused.value.code == "manifest_invalid"


@pytest.mark.parametrize("label", [
    "makerspaces.MakerspacePublicPageRevisionMember",
    "events.EventPageRevisionMember",
    "organizations.OrganizationPublicPageRevisionMember",
])
def test_page_revision_slots_drop_only_stub_profile_pointer(label):
    rows = {
        "makerspaces.MakerspaceMembership": ({"id": 1, "user_id": 2}, {"id": 3, "user_id": 4}),
        "makerspaces.MemberProfile": ({"id": 5, "membership_id": 1}, {"id": 6, "membership_id": 3}),
        label: (
            {"id": 7, "profile_id": 5, "slot": "shared"},
            {"id": 8, "profile_id": 6, "slot": "local"},
            {"id": 9, "profile_id": None, "slot": "empty"},
        ),
    }

    projected = apply_user_closure(rows, SimpleNamespace(stubbed_user_ids={2}))

    assert projected[label] == (
        {"id": 7, "profile_id": None, "slot": "shared"},
        {"id": 8, "profile_id": 6, "slot": "local"},
        {"id": 9, "profile_id": None, "slot": "empty"},
    )
    assert rows[label][0]["profile_id"] == 5


def test_outer_seal_keeps_artifact_created_by_another_writer(tmp_path, monkeypatch):
    bundle = tmp_path / "derived"
    bundle.mkdir()
    (bundle / "database.dump").write_bytes(b"snapshot")
    contents = tenant_dump_envelope.build_tenant_content_ledger(bundle, source_pii_mode="plaintext")
    (bundle / "manifest.json").write_text(
        json.dumps({"source_pii_mode": "plaintext", "contents": contents}), encoding="utf-8",
    )
    artifact = tmp_path / "tenant-dump.tar.age"
    open_tar = tenant_dump_outer_artifact.tarfile.open

    def fake_age(command, **kwargs):
        Path(command[-1]).write_bytes(b"sealed ciphertext")
        return SimpleNamespace(stdin=BytesIO(), wait=lambda: 0, poll=lambda: 0)

    def create_competing_artifact(path=None, mode=None, **kwargs):
        if mode == "x":
            artifact.write_bytes(b"other writer")
        return open_tar(path, mode, **kwargs)

    monkeypatch.setattr(tenant_dump_envelope.subprocess, "Popen", fake_age)
    monkeypatch.setattr(tenant_dump_outer_artifact.tarfile, "open", create_competing_artifact)

    with pytest.raises(TenantDumpBuildError, match="outer bundle could not be sealed"):
        tenant_dump_envelope.seal_outer_bundle(
            bundle, artifact, ("age-recipient",), artifact_id="artifact", capture_id="capture",
            outer_recipient_fingerprints=("outer",), tenant_dek_recipient_fingerprints=("tenant",),
            source_build={"source_hash": "a" * 64}, postgres_major=16, compatibility={},
        )

    assert artifact.read_bytes() == b"other writer"
    assert set(tmp_path.iterdir()) == {bundle, artifact}


@pytest.mark.parametrize("failed_fact", ["static_config_initialized", "cloud_config_digest_matches"])
def test_external_pointer_refuses_invalid_static_config(failed_fact):
    facts = valid_facts()
    store = SimpleNamespace(
        supports_compare_and_swap=True,
        read=lambda: SimpleNamespace(store_version="v1"),
    )
    topology = ExternalPointerAdapter(
        store=store, expected_version="v1", current_identity=lambda: facts.topology.exact_current_identity,
        marker_reader=None, runtime_url=None, invalidate_capabilities=None,
        scheduler_mode="external", complete_writer_set=("backend", "worker"),
        **{failed_fact: False},
    ).preflight()

    with pytest.raises(TenantRestoreRefused, match="Cloud static configuration is missing or drifted"):
        validate_static_preflight(replace(facts, topology=topology))


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
def test_external_scheduler_refuses_invalid_utf8_stdout(monkeypatch):
    run = subprocess.run

    def emit_invalid_utf8(_command, **kwargs):
        return run([sys.executable, "-c", "import sys; sys.stdout.buffer.write(bytes([255]))"], **kwargs)

    monkeypatch.setattr(tenant_restore_scheduler.subprocess, "run", emit_invalid_utf8)
    scheduler = tenant_restore_scheduler.ExternalSchedulerCallbacks(
        "scheduler-provider", required_jobs=("beats",)
    )

    with pytest.raises(TenantRestoreRefused, match="status callback failed or timed out") as refused:
        scheduler.status(run_id="restore")

    assert isinstance(refused.value.__cause__, UnicodeDecodeError)
