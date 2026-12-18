"""Empty-bucket migration fails before rebinding, under a real held PG guard."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
import uuid

import pytest
from django.core.exceptions import FieldError
from django.db import connection
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup.managed.models import ManagedCaptureState
from apps.backup.managed import writers
from apps.backup.models import BackupDestination
from apps.operations.cloud_quotas import bucket_migration
from apps.operations.models import CloudStorageMigrationReceipt, StorageCapabilityState
from apps.storage_capabilities.contracts import StorageIdentity
from config.cloud_database.guards import TransactionGuard
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import StorageFault, exact_error, invoke_failure
from tests.census.completion_probe_store_D06 import ProbeStore
from tests.census.completion_storage_contract_D06 import install
from tests.census.faults_census_D06 import FAULTS, Reply

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_platform, pytest.mark.area_backup]
OWNERS = {"apps/operations/cloud_quotas/bucket_migration.py": ("migrate_empty_binding",)}


class MigrationDiagnosticFailure(AssertionError):
    pass


class MigrationPreflightFailure(AssertionError):
    """Observed product query failure, before the selected transport site."""


def _snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (StorageCapabilityState, CloudStorageMigrationReceipt,
                          ManagedCaptureState, BackupDestination, AuditLog)}


def _invoke_migration_failure(call, injected, preflight_check):
    try:
        return invoke_failure(call, injected)
    except AssertionError as unreached:
        error = unreached.__cause__
        if type(error) is not FieldError:
            raise
        # Only the runtime-confirmed product frame/model/lookup can pin.
        # Other prerequisite failures still fail the reached-site guard.
        trace = error.__traceback__
        frames = []
        while trace is not None:
            frame = trace.tb_frame
            if (frame.f_code.co_name == "_assert_no_application_references"
                    and frame.f_globals.get("__name__") == bucket_migration.__name__):
                frames.append(frame)
            trace = trace.tb_next
        assert len(frames) == 1
        assert frames[0].f_locals["model"]._meta.label == "accounts.MemberSavedAsset"
        assert frames[0].f_locals["rule"].field_name == "object_key"
        assert str(error).split(". Choices are:", 1)[0] == (
            "Cannot resolve keyword 'object_retention_state' into field")
        assert (injected.hits, injected.calls) == ([], [])
        preflight_check()
        raise MigrationPreflightFailure(
            "CENSUS-D06-35: private bucket preflight uses evidence retention relation for account assets") from error


@contextmanager
def held_guard():
    # Keep every production guard assertion. The real database session holds the
    # same exclusive operation key while domain transactions commit independently.
    key = (734321, 1)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid(), pg_advisory_lock(%s, %s)", key)
        pid = cursor.fetchone()[0]
    guard = TransactionGuard(connection.connection, pid, key)
    try:
        guard.assert_valid()
        yield guard
        guard.assert_valid()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s, %s)", key)
            assert cursor.fetchone() == (True,)


def prepare(site, fault, monkeypatch, settings, tmp_path, guard):
    from apps.backup import offsite_client
    from apps.storage_capabilities import upload_probes
    injected = StorageFault(site, fault)
    source = install(tmp_path, settings, injected.sdk)["private"]
    destination = replace(source, identity=StorageIdentity.build(source.identity.endpoint, "auto", "new-private"))
    remote = ProbeStore(injected, source)
    injected.sdk.generate_presigned_url.return_value = "https://s3.example.test/probe?signed=yes"
    def http(request, **kwargs):
        reply = Reply("success", body=b"")
        reply.status = 403 if request.get_header("Content-type") == "application/pdf" else 200
        if reply.status == 200:
            key = injected.sdk.generate_presigned_url.call_args.kwargs["Params"]["Key"]
            remote.objects[key] = {"data": request.data}
        return reply
    monkeypatch.setattr(upload_probes, "urlopen", http)
    from unittest.mock import Mock
    retired_sdk = Mock()
    retired_sdk.meta.endpoint_url, retired_sdk.meta.region_name = source.identity.endpoint, source.identity.region
    monkeypatch.setattr(offsite_client, "client_for", lambda **kw: retired_sdk)
    actor = User.objects.create_superuser(username="census-migration", password=None)
    retired = BackupDestination(name="retired-census", enabled=False, bucket="private",
        endpoint_url=source.identity.endpoint, region="auto", created_by=actor)
    retired.set_access_key_id("test-access")
    retired.set_secret_access_key("test-secret")
    retired.save()
    ManagedCaptureState.objects.get_or_create(pk=1)
    owner = uuid.uuid4()
    paused = writers.pause_capture(owner, guard, max_presign_ttl=1, transfer_bound=1)
    now = paused.drain_until + timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: now)
    assert writers.assert_capture_drained(owner, guard) == paused.generation
    before = list(StorageCapabilityState.objects.order_by("pk").values_list(
        "identity_fingerprint", "logical_role", "generation", "history_possible"))
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    preflight_rows = _snapshot()
    def preflight_check():
        assert _snapshot() == preflight_rows
        assert remote.objects == {}
        assert ManagedCaptureState.objects.get(pk=1).paused_by == owner
        assert not CloudStorageMigrationReceipt.objects.exists()
        guard.assert_valid()
    def check():
        assert list(StorageCapabilityState.objects.order_by("pk").values_list(
            "identity_fingerprint", "logical_role", "generation", "history_possible")) == before
        assert not CloudStorageMigrationReceipt.objects.exists()
        assert ManagedCaptureState.objects.get(pk=1).paused_by == owner
        # Source qualification is a real, completed prerequisite, including
        # conditional writes, signed upload policy and deletion of every probe.
        assert remote.objects == {}
        assert list(AuditLog.objects.exclude(pk__in=audit_ids).values_list("action", flat=True)) == ["storage.capabilities_verified"]
        assert not StorageCapabilityState.objects.filter(identity_fingerprint=destination.identity.fingerprint).exists()
        guard.assert_valid()
    call = lambda: bucket_migration.migrate_empty_binding(actor=actor, role="private",
        source_contract=source, destination_contract=destination, source_client=injected.sdk,
        destination_client=injected.sdk, retired_destination=retired, owner=owner, guard=guard)
    return injected, call, check, preflight_check


@pytest.mark.parametrize("site,fault", [(s, f) for s in sites_for("bucket_migration_completion") for f in FAULTS],
                         ids=lambda value: getattr(value, "key", value))
def test_empty_bucket_failure_never_rebinds_or_releases_pause(site, fault, monkeypatch, settings, tmp_path):
    with held_guard() as guard:
        injected, call, check, preflight_check = prepare(site, fault, monkeypatch, settings, tmp_path, guard)
        result, error = _invoke_migration_failure(call, injected, preflight_check)
        exact_error(error, type(injected.error))
        assert result is None
        check()
        assert all(body.closed for body in injected.bodies)


def test_failed_migration_retains_binding_and_operator_pause(monkeypatch, settings, tmp_path, caplog):
    site = next(s for s in sites_for("bucket_migration_completion") if s.callee.endswith("list_objects_v2"))
    with held_guard() as guard:
        injected, call, check, preflight_check = prepare(site, "timeout", monkeypatch, settings, tmp_path, guard)
        result, error = _invoke_migration_failure(call, injected, preflight_check)
        exact_error(error, type(injected.error))
        assert result is None
        check()
        logs = [r for r in caplog.records if r.name == bucket_migration.__name__
                and r.__dict__.get("error_code") == "storage_unavailable"]
        if len(logs) != 1:
            raise MigrationDiagnosticFailure("Expected one sanitized failed-migration diagnostic")
