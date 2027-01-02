"""A passing fault while the parts are put together keeps them; only a broken archive is final."""
import errno
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from botocore.exceptions import EndpointConnectionError

from apps.audit import services as audit
from apps.operations.cloud_jobs import admission
from apps.tenant_migration import cloud_import_staging, services_import_staging
from apps.tenant_migration.import_disk import ImportDiskFullError
from apps.tenant_migration.protocol_errors import ImportStateError


def _run(monkeypatch, fault):
    seen = SimpleNamespace(final=None, saved=(), lease_deleted=False)
    job = SimpleNamespace(pk=7, archive_path="cloud-upload:7", status="pending", failure_code="", failure_detail="")
    job.save = lambda update_fields: setattr(seen, "saved", update_fields)
    lease = SimpleNamespace(delete=lambda: setattr(seen, "lease_deleted", True))
    query = SimpleNamespace(first=lambda: job)
    model = SimpleNamespace(objects=SimpleNamespace(filter=lambda **kwargs: query))

    @contextmanager
    def fence(job_id, token):
        yield lease, job

    def assemble(value):
        raise fault

    monkeypatch.setattr(admission, "admit_import", lambda value: True)
    monkeypatch.setattr(cloud_import_staging, "TenantImportJob", model)
    monkeypatch.setattr(cloud_import_staging, "User", model)
    monkeypatch.setattr(cloud_import_staging, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(cloud_import_staging, "_assemble", assemble)
    monkeypatch.setattr(services_import_staging, "_claim_staging_lease", lambda job_id: ("token", job))
    monkeypatch.setattr(services_import_staging, "_staging_fence", fence)
    monkeypatch.setattr(services_import_staging, "_persist_staging_failure",
                        lambda job_id, token, actor, exc, code: setattr(seen, "final", exc))
    monkeypatch.setattr(audit, "record", lambda *args, **kwargs: None)
    cloud_import_staging.stage(7, 1)
    return seen, job


@pytest.mark.parametrize("fault, code", [
    (ImportDiskFullError("no room"), "server_disk_full"),
    (OSError(errno.ENOSPC, "full"), "server_disk_full"),
    (EndpointConnectionError(endpoint_url="http://storage"), "storage_unavailable"),
    (RuntimeError("storage probe failed"), "storage_unavailable"),
])
def test_a_passing_fault_keeps_the_parts_and_the_job_pending(monkeypatch, fault, code):
    seen, job = _run(monkeypatch, fault)
    assert seen.final is None
    assert job.status == "pending" and job.archive_path == "cloud-upload:7"
    assert job.failure_code == code and job.failure_detail
    assert "failure_detail" in seen.saved and seen.lease_deleted


@pytest.mark.parametrize("fault", [
    ImportStateError("The encrypted archive digest does not match."), ValueError("unavailable or expired"),
])
def test_a_broken_archive_is_final(monkeypatch, fault):
    seen, job = _run(monkeypatch, fault)
    assert seen.final is fault and not job.failure_code
