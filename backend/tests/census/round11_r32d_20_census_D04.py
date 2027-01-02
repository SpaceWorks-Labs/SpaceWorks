"""Round 32 lane D shard 20 (decisions 627, 760, 1016): tenant import uploads (persisted jobs; the staging store is a named in-memory stand-in, the temporal expressions are the real ones).

* ``services_import_upload.start_import_upload``  a self-host upload job is idle-leased for 24 ELAPSED hours from the call instant (``expires_at = now + UPLOAD_IDLE_TTL``)
* ``cloud_import_upload.receive``  chunks are accepted while ``expires_at > now`` and refused AT the expiry instant (``expires_at <= now``); an accepted chunk advances the received offset
* ``cloud_import_upload.assemble``  (no database) the assembled archive is retained until ``max(job.expires_at, now + DATA_EXPORT_RETENTION_SECONDS)``: a later job expiry wins, a tie keeps it, otherwise the clock
  based retention applies
"""
import hashlib
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(hours=24)


def start_upload(case, patch):
    from django.conf import settings
    from apps.accounts.models import User
    from apps.tenant_migration.services_import_upload import UPLOAD_IDLE_TTL, start_import_upload
    assert UPLOAD_IDLE_TTL == DAY
    actor = User.objects.create_superuser(username="r32d-up-" + uuid4().hex[:8], password="secret")
    with TemporaryDirectory(prefix="r32d-ops-") as ops:
        patch.setattr(settings, "BACKUP_OPS_DIR", ops, raising=False)
        patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "host", raising=False)
        for at in edges(case):
            freeze(patch, at)
            job = start_import_upload(actor=actor, source_archive_digest="a" * 64, archive_bytes=10)
            assert job.expires_at == at + DAY and job.status == "uploading" and Path(job.archive_path).exists(), (case.name, at)


def receive(case, patch):
    from apps.accounts.models import User
    from apps.tenant_migration import cloud_import_upload as module
    from apps.tenant_migration.models_import_job import TenantImportJob
    from apps.tenant_migration.protocol_errors import ImportStateError
    actor = User.objects.create_superuser(username="r32d-rx-" + uuid4().hex[:8], password="secret")
    patch.setattr(module, "staging", NS(store=lambda path, **kw: "locator", select=lambda locator: None, retire=lambda locator: None))
    expires = case.bounds[1]
    for at, accepted in ((expires - EDGE, True), (expires, False), (expires + EDGE, False)):
        job = TenantImportJob.objects.create(actor=actor, source_archive_digest="a" * 64, archive_path="cloud-upload:x", status=TenantImportJob.Status.UPLOADING, upload_total_bytes=10, expires_at=expires)
        freeze(patch, at)
        if accepted:
            assert module.receive(actor, job.pk, 0, b"abc").upload_received_bytes == 3, (case.name, at)
        else:
            with pytest.raises(ImportStateError):
                module.receive(actor, job.pk, 0, b"abc")
            job.refresh_from_db()
            assert job.upload_received_bytes == 0, (case.name, at)


def assemble(case, patch):
    from django.conf import settings
    from apps.tenant_migration import cloud_import_upload as module
    data = b"encrypted-archive-bytes"
    stored = []

    @contextmanager
    def materialize(locator):
        with TemporaryDirectory(prefix="r32d-part-") as folder:
            part = Path(folder, "part")
            part.write_bytes(data)
            yield part
    patch.setattr(module, "staging", NS(latest=lambda owner, label: "chunk", materialize=materialize, store=lambda path, **kw: stored.append(kw) or "archive"))
    patch.setattr(settings, "DATA_EXPORT_RETENTION_SECONDS", 3600, raising=False)
    retention = timedelta(seconds=3600)
    job = NS(pk=uuid4(), upload_total_bytes=len(data), source_archive_digest=hashlib.sha256(data).hexdigest(), expires_at=case.bounds[1])
    now_edges = ((job.expires_at - retention - EDGE, job.expires_at), (job.expires_at - retention, job.expires_at), (job.expires_at - retention + EDGE, job.expires_at + EDGE))
    for now, expected in now_edges:
        freeze(patch, now)
        assert module.assemble(job) == "archive" and stored[-1]["expires_at"] == expected, (case.name, now)


_T = "tenant_migration."
CASES = {
    key(_T + "services_import_upload", "start_import_upload"): start_upload,
    key(_T + "cloud_import_upload", "receive"): receive,
    key(_T + "cloud_import_upload", "assemble"): assemble,
}
DATABASE_CASES = {key(_T + "services_import_upload", "start_import_upload"), key(_T + "cloud_import_upload", "receive")}
