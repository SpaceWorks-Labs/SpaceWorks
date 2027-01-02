"""The console move of one space, every step over HTTP with production times (reviews G2-1 to G2-12).

Only the clock and the object storage are replaced. PostgreSQL and the ``age`` tools are needed.
"""
import io
import os
import shutil
import subprocess
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import pii_access
from apps.audit.models import AuditLog
from apps.data_export import storage
from apps.data_export.models import DataExportJob
from apps.data_export.tasks import purge_expired_exports_task
from apps.encryption.services import get_or_create_active_dek
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import source_gate
from apps.tenant_migration.deployment_keys import public_deployment_identity
from apps.tenant_migration.models import SourceMigrationGate, TenantMigrationExportJob
from apps.tenant_migration.tasks import run_migration_export_job_task
from tests.encryption.conftest import enabled_encryption
from tests.r2_superadmin_local.helpers import api, space
from tests.tenant_migration.protocol_helpers import external_identity, superadmin

pytestmark = pytest.mark.django_db(transaction=True)
State = SourceMigrationGate.State


@pytest.fixture(autouse=True)
def encrypting():
    with enabled_encryption():  # only a server that encrypts can move a space
        yield


@pytest.fixture
def clock(monkeypatch, settings):
    """Production times; the wait in the freeze moves the clock instead of sleeping."""
    settings.DATA_EXPORT_DEADLINE_SECONDS = settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 900
    real, passed = timezone.now, [timedelta()]
    monkeypatch.setattr(timezone, "now", lambda: real() + passed[0])

    def move(seconds):
        passed[0] += timedelta(seconds=seconds + 1)

    monkeypatch.setitem(source_gate.quiesced_snapshot.__wrapped__.__kwdefaults__, "sleep", move)
    return move


@pytest.fixture
def bucket(monkeypatch):
    held = {}
    monkeypatch.setattr(storage, "_upload_archive_bytes",
                        lambda key, path, _type: held.__setitem__(key, open(path, "rb").read()))
    monkeypatch.setattr(storage, "open_archive", lambda key: io.BytesIO(held[key]))
    monkeypatch.setattr(storage, "delete_object", lambda key: held.pop(key, None) or True)
    return held


def _recipient(tmp_path):
    if not shutil.which("age-keygen"):  # the test image has it: there a missing one fails
        (pytest.fail if os.path.exists("/.dockerenv") else pytest.skip)("age-keygen is not installed")
    identity = tmp_path / "target.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    return subprocess.run(["age-keygen", "-y", str(identity)], check=True, capture_output=True,
                          text=True).stdout.strip()


def _request_and_approve(monkeypatch, tmp_path, lab, root):
    """Disclosure, approval, personal-data window and the export request; returns the queued job."""
    get_or_create_active_dek(lab.pk)
    recipient, queued = _recipient(tmp_path), []
    monkeypatch.setattr("apps.tenant_migration.views_admission_export.dispatch",
                        lambda _task, job_id: queued.append(job_id))  # the broker: the worker runs below
    client = api(root)
    pii_access.open_grant(root, lab, "Exporting the space for its move")
    closure = client.get(reverse("tenant-migration-disclosure-closure", args=(lab.pk,))).json()
    decisions = [{"user_id": item["id"], "approved": True} for item in closure["identities"]]
    approval = client.post(reverse("tenant-migration-disclosure-approvals", args=(lab.pk,)),
                           {"digest": closure["digest"], "decisions": decisions}, format="json")
    assert approval.status_code == 201, approval.json()
    asked = client.post(reverse("tenant-migration-exports", args=(lab.pk,)),
                        {"approval_id": approval.json()["id"], "target_age_recipient": recipient}, format="json")
    assert asked.status_code == 202, asked.json()
    return DataExportJob.objects.get(pk=queued[0])


def test_the_whole_console_move(monkeypatch, tmp_path, clock, bucket, settings):
    lab, root = space("console-move"), superadmin("console-move")
    job = _request_and_approve(monkeypatch, tmp_path, lab, root)
    run_migration_export_job_task(str(job.pk))  # freeze, wait, capture, upload, finalize
    job.refresh_from_db()
    assert job.status == DataExportJob.Status.AVAILABLE, job.failure_detail
    assert SourceMigrationGate.objects.get(pk=lab.pk).state == State.QUIESCED

    client = api(root)
    link = client.post(reverse("tenant-migration-export-download-url", args=(lab.pk, job.pk)))
    assert link.status_code == 200, link.json()
    download = api().get(urlsplit(link.json()["url"]).path)
    assert download.status_code == 200
    assert b"".join(download.streaming_content) == bucket[job.object_key]

    digest = TenantMigrationExportJob.objects.get(export_job=job).archive_digest
    target, _private = external_identity("target-deployment")
    pair = client.post(reverse("tenant-migration-pairings"), {
        "migration_id": str(job.pk), "source_tenant_id": str(lab.pk), "archive_digest": digest,
        "source": public_deployment_identity(), "target": target}, format="json")
    assert pair.status_code == 201, pair.json()
    renewed = client.post(reverse("tenant-migration-source-quiesce", args=(lab.pk, job.pk)))
    assert renewed.status_code == 200, renewed.json()
    retired = client.post(reverse("tenant-migration-source-archive", args=(lab.pk, pair.json()["id"])))
    assert retired.status_code == 200, retired.json()
    assert SourceMigrationGate.objects.get(pk=lab.pk).state == State.MIGRATED_OUT
    assert Makerspace.objects.get(pk=lab.pk).archived_at is not None

    clock(settings.DATA_EXPORT_RETENTION_SECONDS)  # the file holds the whole space's personal data (review G3-2)
    purge_expired_exports_task.run()
    assert job.object_key not in bucket and not DataExportJob.objects.filter(pk=job.pk).exists()
    assert AuditLog.objects.filter(makerspace=lab, action="data_export.expired").count() == 1


@pytest.mark.parametrize("fault", ["storage", "overlong"])
def test_a_failed_console_export_ends_its_freeze(monkeypatch, tmp_path, clock, bucket, fault):
    lab, root = space(f"console-{fault}"), superadmin(f"console-{fault}")
    job = _request_and_approve(monkeypatch, tmp_path, lab, root)

    def upload(_key, _path, _type):
        raise storage.ExportStorageError("no bucket")

    if fault == "storage":
        monkeypatch.setattr(storage, "_upload_archive_bytes", upload)
    else:  # the copy takes longer than the run may
        real_upload = storage.upload_archive

        def late(*args, **kwargs):
            clock(2000)
            return real_upload(*args, **kwargs)

        monkeypatch.setattr(storage, "upload_archive", late)
    run_migration_export_job_task(str(job.pk))
    job.refresh_from_db()
    assert job.status == DataExportJob.Status.FAILED
    assert job.failure_code == ("internal_error" if fault == "storage" else "deadline_exceeded")
    assert SourceMigrationGate.objects.get(pk=lab.pk).state == State.OPEN
    refused = api(root).post(reverse("tenant-migration-export-download-url", args=(lab.pk, job.pk)))
    assert refused.status_code in (400, 409), refused.status_code
