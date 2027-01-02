"""Round 34 lane D shard 06 (decisions 627, 760, 1016): tenant migration (persisted worlds of the tenant_migration suites), real function bodies.

* ``portable_shells.create_shells``  an imported shell is stamped ``merged_at`` (survivor travelled) or ``retired_at`` (it did not) with the import instant
* ``services_export_job.create_migration_export_job``  the export expires ``DATA_EXPORT_RETENTION_SECONDS`` ELAPSED seconds after the request instant
* ``selfhost_move_import.import_selfhost_move``  the staged upload is accepted with ``expires_at = now + DATA_EXPORT_RETENTION_SECONDS`` (the staging pipeline behind it is a named stand-in that stops the run)
* ``views_import.TenantImportListCreateView.post``  the same retention window on the routed upload (real multipart request)
* ``tenant_dump_publication.publish_tenant_dump``  publication stamps ``published_at`` with the call instant and the download token expires ``BACKUP_DOWNLOAD_TTL_SECONDS`` later (lineage proof stubbed, money fence real)
* ``source_gate.quiesced_snapshot``  the drain sleep is exactly ``presign_drain_until - now``, QUIESCED is stamped at the drained instant, and a lease that ends AT the drained instant (``lease_expires_at <= now``) is refused
"""
import hashlib
import json
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

RETENTION = 5 * 3600


def shells(case, patch):
    from apps.accounts.models import User
    from apps.tenant_migration.portable_shells import ALIASES_PATH, create_shells
    from apps.tenant_migration.models_import_job import TenantImportJob
    at = case.now
    freeze(patch, at)
    survivor = User.objects.create_user(username="r34d-survivor-" + uuid.uuid4().hex[:8], email=uuid.uuid4().hex[:8] + "@example.test")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "global").mkdir()
        (root / ALIASES_PATH).write_text(json.dumps({"aliases": {"9000001": "9000003"}}), encoding="utf-8")
        archive = SimpleNamespace(root=root, json=lambda path: json.loads((root / path).read_text(encoding="utf-8")))
        ids = {9000001: None, 9000002: None, 9000003: survivor.pk}
        for source in (9000001, 9000002):
            ids[source] = User.objects.order_by("-pk").values_list("pk", flat=True).first() + 1000 + source % 10
        pk_map = SimpleNamespace(lookup=lambda model, source_id: ids[int(source_id)])
        joined = (at - timedelta(days=30)).isoformat()
        sources = [{"id": 9000001, "date_joined": joined}, {"id": 9000002, "date_joined": joined}]
        from apps.makerspaces.models import Makerspace
        target = Makerspace.objects.create(name="r34d shell target", slug="r34d-shell-" + uuid.uuid4().hex[:8], lifecycle_state=Makerspace.LifecycleState.IMPORTING)
        # The account guard admits shells only inside a running import: a real job in ``materializing``.
        job = TenantImportJob.objects.create(id=uuid.uuid4(), source_archive_digest="a" * 64, source_makerspace_id="1", source_makerspace_slug="source-lab", source_makerspace_name="Source Lab",
                                             source_deployment_id=str(uuid.uuid4()), target_makerspace=target, status=TenantImportJob.Status.MATERIALIZING, verification_report={}, expires_at=at + timedelta(days=1))
        created, remapped = create_shells(archive, job, pk_map, sources)
    assert (created, remapped) == (2, 1), case.name
    merged, retired = User.objects.get(pk=ids[9000001]), User.objects.get(pk=ids[9000002])
    assert merged.merged_into_id == survivor.pk and merged.merged_at == at and merged.retired_at is None, (case.name, merged.merged_at)
    assert retired.merged_into_id is None and retired.merged_at is None and retired.retired_at == at, (case.name, retired.retired_at)


def export_job(case, patch):
    from django.conf import settings
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.admission import compute_pending_closure
    from apps.tenant_migration.models_protocol import DisclosureClosureApproval
    from apps.tenant_migration.services_export_job import create_migration_export_job
    from tests.tenant_migration.protocol_helpers import superadmin
    at = case.now
    freeze(patch, at)
    patch.setattr(settings, "DATA_EXPORT_RETENTION_SECONDS", RETENTION, raising=False)
    actor = superadmin("r34d-export-" + case.name)
    space = Makerspace.objects.create(name="r34d export", slug="r34d-export-" + uuid.uuid4().hex[:8])
    current = compute_pending_closure(space)
    approval = DisclosureClosureApproval.objects.create(makerspace=space, closure_digest=current["digest"], identity_ids=[str(item["id"]) for item in current["identities"]],
                                                        approved_identity_ids=[], approved_by=actor)
    from apps.tenant_migration import services_export_job
    # The recipient's form and the server's readiness to move have their own tests; only the retention stamp is under proof.
    patch.setattr(services_export_job, "canonical_recipient", lambda raw: raw)
    patch.setattr(services_export_job, "check_server_can_move", lambda space: None)
    job = create_migration_export_job(actor=actor, makerspace=space, approval=approval, target_age_recipient="age1" + "q" * 24)
    assert job.expires_at == at + timedelta(seconds=RETENTION), (case.name, job.expires_at)


def selfhost(case, patch):
    from django.conf import settings
    from apps.tenant_migration import selfhost_move_import
    from tests.tenant_migration.protocol_helpers import superadmin
    at = case.now
    freeze(patch, at)
    captured = {}

    class Stop(Exception):
        pass

    def accept(**kwargs):
        captured.update(kwargs)
        raise Stop

    patch.setattr("apps.tenant_migration.services_import_staging.accept_import_upload", accept)
    patch.setattr(settings, "DATA_EXPORT_RETENTION_SECONDS", RETENTION, raising=False)
    actor = superadmin("r34d-selfhost-" + case.name)
    with tempfile.TemporaryDirectory() as folder:
        patch.setattr(settings, "BACKUP_OPS_DIR", str(Path(folder, "ops")), raising=False)
        archive = Path(folder, "move.tar.age")
        archive.write_bytes(b"encrypted archive")
        try:
            selfhost_move_import.import_selfhost_move(actor, archive, hashlib.sha256(b"encrypted archive").hexdigest())
        except Stop:
            pass
        else:
            raise AssertionError("the staging stand-in was not reached")
    assert captured["expires_at"] == at + timedelta(seconds=RETENTION), (case.name, captured["expires_at"])


def import_post(case, patch):
    from django.conf import settings
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.urls import reverse
    from rest_framework.test import APIClient
    from apps.tenant_migration.models import TenantImportJob
    from tests.tenant_migration.protocol_helpers import superadmin
    at = case.now
    freeze(patch, at)
    patch.setattr(settings, "DATA_EXPORT_RETENTION_SECONDS", RETENTION, raising=False)
    actor = superadmin("r34d-import-" + case.name)
    client = APIClient()
    client.force_authenticate(actor)
    payload = b"encrypted archive"
    with tempfile.TemporaryDirectory() as folder:
        patch.setattr(settings, "BACKUP_OPS_DIR", str(Path(folder, "ops")), raising=False)
        answer = client.post(reverse("tenant-migration-imports"), {"archive": SimpleUploadedFile("import.tar.age", payload),
                             "source_archive_digest": hashlib.sha256(payload).hexdigest()}, format="multipart")
        assert answer.status_code == 202, answer.content
        job = TenantImportJob.objects.get()
        assert job.expires_at == at + timedelta(seconds=RETENTION), (case.name, job.expires_at)


def publish(case, patch):
    import hmac
    from django.conf import settings
    from apps.tenant_migration import tenant_dump_publication as publication
    from apps.tenant_migration.models import TenantDumpCapture
    from apps.tenant_migration.money_digest import money_fingerprint
    from tests.tenant_migration.tenant_dump_d3_helpers import makerspace, manager
    from tests.tenant_migration.test_tenant_dump_publication_d3 import _pending_capture
    at = case.now
    for name, value in (("AUDIT_ATTESTATION_ANCHOR_BACKEND", "object_storage"), ("AUDIT_ATTESTATION_S3_BUCKET", "r34d-audit-anchors"),
                        ("AUDIT_ATTESTATION_RETENTION_DAYS", 1), ("AUDIT_ATTESTATION_DEPLOYMENT_ID", "r34d-deployment")):
        patch.setattr(settings, name, value, raising=False)
    patch.setattr("apps.tenant_migration.tenant_dump_audit_anchors.ObjectStorageAnchorSink.fetch_scope_head", lambda *_: (-1, None, None))
    space = makerspace("r34d-publication-" + case.name)
    actor = manager(space)
    capture = _pending_capture(space, actor)
    capture.money_fingerprint_sha256 = money_fingerprint(space.pk)
    capture.artifact_sha256, capture.artifact_size_bytes = "a" * 64, 123
    capture.save()
    freeze(patch, at)
    patch.setattr(publication, "_verify_publication_lineage", Mock())
    patch.setattr(publication, "_delete_capture_staging", Mock())
    patch.setattr(publication.storage, "delete_archive", Mock())
    published, token = publication.publish_tenant_dump(capture.pk)
    assert published.status == TenantDumpCapture.Status.PUBLISHED and published.published_at == at, (case.name, published.published_at)
    assert published.download_token_expires_at == at + timedelta(seconds=settings.BACKUP_DOWNLOAD_TTL_SECONDS), (case.name, published.download_token_expires_at)
    assert published.download_token_digest == hmac.new(settings.SECRET_KEY.encode(), token.encode(), hashlib.sha256).hexdigest()


def gate(case, patch):
    from django.conf import settings
    from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError
    from apps.tenant_migration.models import SourceMigrationGate
    from apps.tenant_migration.source_gate import quiesced_snapshot
    from tests.tenant_migration.source_gate_helpers import make_actor, make_space
    at = case.now
    clock = [at]
    patch.setattr("django.utils.timezone.now", lambda: clock[0])
    drain = 3
    sleeps = []

    def sleep(amount):
        sleeps.append(amount)
        clock[0] += timedelta(seconds=amount)

    def run(label, lease_seconds, drain_seconds):
        clock[0] = at
        sleeps.clear()
        patch.setattr(settings, "TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS", drain_seconds, raising=False)
        patch.setattr(settings, "TENANT_MIGRATION_GATE_LEASE_SECONDS", lease_seconds, raising=False)
        space, actor = make_space("r34d-gate-" + label), make_actor("r34d-gate")
        with quiesced_snapshot(space, actor, sleep=sleep):
            row = SourceMigrationGate.objects.get(makerspace=space)
            return space, row

    space, row = run("ok", drain + 1, drain)
    assert sleeps == [float(drain)] and clock[0] == at + timedelta(seconds=drain), (case.name, sleeps)
    assert row.presign_drain_until == at + timedelta(seconds=drain) and row.quiesced_at == at + timedelta(seconds=drain), (case.name, row.quiesced_at)
    assert row.state == SourceMigrationGate.State.QUIESCED and row.lease_expires_at == at + timedelta(seconds=drain + 1), case.name
    space, row = run("none", 10, 0)
    assert sleeps == [] and row.quiesced_at == at, (case.name, sleeps, row.quiesced_at)
    try:
        run("expired", drain, drain)
    except SourceMigrationOwnershipError as refusal:
        assert "lease has expired" in str(refusal), case.name
    else:
        raise AssertionError((case.name, "a lease ending at the drained instant must be refused"))


_T = "tenant_migration."
CASES = {
    key(_T + "portable_shells", "create_shells"): shells,
    key(_T + "services_export_job", "create_migration_export_job"): export_job,
    key(_T + "selfhost_move_import", "import_selfhost_move"): selfhost,
    key(_T + "views_import", "TenantImportListCreateView.post"): import_post,
    key(_T + "tenant_dump_publication", "publish_tenant_dump"): publish,
    key(_T + "source_gate", "quiesced_snapshot"): gate,
}
TRANSACTIONAL_CASES = {key(_T + "tenant_dump_publication", "publish_tenant_dump"), key(_T + "source_gate", "quiesced_snapshot")}
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES
