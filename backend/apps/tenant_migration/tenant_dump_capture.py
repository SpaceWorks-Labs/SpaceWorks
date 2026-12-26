"""Request and materialize one immutable Lane D source capture."""

import logging

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.core.lock_order import lock_audited_rows, lock_makerspace
from apps.audit import services as audit
from apps.backup import storage
from apps.backup.digests import sha256_file

from .deployment_keys import public_deployment_identity
from .gate_locks import acquire_exclusive
from .models import TenantDumpCapture
from .models_source_gate import SourceMigrationGate
from .object_export import capture_tenant_objects
from .preflight import SourcePreflightError, check_pending_provider_refunds, check_server_can_move
from .source_gate import quiesced_snapshot
from .source_gate_release import release_after_copy_capture, release_failed_run
from .tenant_dump_capture_database import capture_database_image
from .tenant_dump_catalog import CATALOG_SCHEMA_SHA256, validate_catalog
from .tenant_dump_errors import TenantDumpBuildError
from .money_digest import money_fingerprint
from .tenant_dump_lineage import canonical_digest, object_ledger
from .tenant_dump_recipients import one_shot_tenant_recipients
from .tenant_dump_staging import create_capture_root, delete_owned_root


logger = logging.getLogger(__name__)


def request_tenant_dump_capture(actor, makerspace, *, recipients):
    """Record one tenant-exit request with its one-shot tenant recipients (#111 Q7).

    The recipients are the public age keys the operator supplies for this export
    only. They seal the tenant DEK envelope and, with the platform key, the outer
    envelope; nothing about them is kept as standing custody state.
    """
    validate_catalog()
    tenant_recipients = one_shot_tenant_recipients(recipients)
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
        from .cloud_portable import qualify_portable_export
        qualify_portable_export()
    check_server_can_move(makerspace)
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="lock_only")
        capture = TenantDumpCapture.objects.create(
            makerspace=makerspace,
            requested_by=actor,
            source_deployment_identity=public_deployment_identity(),
            source_makerspace_id=makerspace.pk,
            source_makerspace_slug=makerspace.slug,
            tenant_recipients=list(tenant_recipients),
            source_encryption_mode=bool(settings.PII_ENCRYPTION_ENABLED),
            catalog_digest=CATALOG_SCHEMA_SHA256,
        )
        origin = {}
        if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
            from apps.backup.managed.legacy_staging import request_origin
            origin = request_origin(capture)
        audit.record(
            actor,
            "tenant_migration.tenant_dump_requested",
            makerspace=makerspace,
            target=capture,
            meta={
                # Managed staging origin: literal keys (None on a host deployment)
                # so the audit presentation guard can project them.
                "staging_backend": origin.get("staging_backend"),
                "staging_capture_id": origin.get("staging_capture_id"),
                "staging_deployment_id": origin.get("staging_deployment_id"),
                "staging_database_uuid": origin.get("staging_database_uuid"),
                "recipient_fingerprints": [
                    item["fingerprint"] for item in tenant_recipients
                ],
            },
        )
    return capture


def capture_tenant_dump_source(capture_id, *, sleep=None, storage_modes=None):
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
        from .cloud_portable import ensure_qualified
        ensure_qualified()
    from .cloud_capture_scope import capture_scope
    modes = storage_modes or _storage_modes()
    with capture_scope(capture_id, modes):
        return _capture_tenant_dump_source(capture_id, sleep=sleep, storage_modes=modes)


def _capture_tenant_dump_source(capture_id, *, sleep=None, storage_modes=None):
    """Freeze database plus exact object bytes, persist lineage, then reopen source."""
    capture = _claim_capture(capture_id)
    root = None
    claimed = []
    lineage_persisted = False
    try:
        check_server_can_move(capture.makerspace)  # before the pause
        root = create_capture_root(capture.pk)
        gate_kwargs = {
            "purpose": SourceMigrationGate.Purpose.COPY_CAPTURE,
            "owner_id": capture.pk,  # the sweep finds the run behind an abandoned freeze by this
            "on_claim": claimed.append,
        }
        if sleep is not None:
            gate_kwargs["sleep"] = sleep
        with quiesced_snapshot(
            capture.makerspace,
            capture.requested_by,
            **gate_kwargs,
        ) as lease:
            check_pending_provider_refunds(capture.makerspace_id)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT transaction_timestamp(), current_setting('server_version_num')"
                )
                snapshot_at, server_version_num = cursor.fetchone()
                cursor.execute("SELECT pg_export_snapshot()")
                snapshot_id = cursor.fetchone()[0]
            database_image = capture_database_image(
                snapshot_id, root / "database.source.dump"
            )
            modes = storage_modes or _storage_modes()
            objects = capture_tenant_objects(root, capture.makerspace, modes)
            # Taken INSIDE the gate, against the same quiesced state as the image, so
            # the digest describes exactly what the artifact will carry.
            money_sha256 = money_fingerprint(capture.makerspace_id)

        if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
            from .cloud_capture_staging import persist
            persist(capture.pk, root, "source")
        ledger = object_ledger(objects)
        database_sha256 = sha256_file(database_image)
        ledger_sha256 = canonical_digest(ledger)
        _complete_capture(
            capture.pk,
            lease=lease,
            snapshot_at=snapshot_at,
            source_postgres_major=int(server_version_num) // 10000,
            database_sha256=database_sha256,
            objects=ledger,
            object_ledger_sha256=ledger_sha256,
            money_fingerprint_sha256=money_sha256,
        )
        lineage_persisted = True
        release_after_copy_capture(lease, actor=capture.requested_by)
        return TenantDumpCapture.objects.get(pk=capture.pk)
    except Exception as exc:
        if root is not None and not lineage_persisted:
            try:
                delete_owned_root(capture.pk)
            except Exception:
                logger.exception(
                    "tenant_dump_capture_cleanup_failed",
                    extra={"capture_id": str(capture.pk)},
                )
        _fail_capture(capture.pk, exc, claimed)
        raise


@transaction.atomic
def _claim_capture(capture_id):
    capture = lock_audited_rows(TenantDumpCapture.objects.filter(pk=capture_id), role="lock_only").get()
    if capture.status != TenantDumpCapture.Status.REQUESTED:
        raise TenantDumpBuildError("The Lane D capture is not awaiting capture.")
    if capture.catalog_digest != CATALOG_SCHEMA_SHA256:
        raise TenantDumpBuildError("Pending captures must finish on the release that started them.")
    capture.status = TenantDumpCapture.Status.CAPTURING
    capture.refusal_code = ""
    capture.refusal_detail = ""
    capture.save(
        update_fields=("status", "refusal_code", "refusal_detail", "updated_at")
    )
    return capture


@transaction.atomic
def _complete_capture(
    capture_id,
    *,
    lease,
    snapshot_at,
    source_postgres_major,
    database_sha256,
    objects,
    object_ledger_sha256,
    money_fingerprint_sha256="",
):
    capture = lock_audited_rows(TenantDumpCapture.objects.filter(pk=capture_id), role="lock_only").get()
    if capture.status != TenantDumpCapture.Status.CAPTURING:
        raise TenantDumpBuildError("The Lane D capture changed state during capture.")
    capture.status = TenantDumpCapture.Status.CAPTURED
    capture.gate_owner_id = lease.owner_id
    capture.gate_fencing_token = lease.fencing_token
    capture.database_snapshot_at = snapshot_at
    capture.source_postgres_major = source_postgres_major
    capture.database_image_sha256 = database_sha256
    capture.object_ledger = list(objects)
    capture.object_ledger_sha256 = object_ledger_sha256
    capture.money_fingerprint_sha256 = money_fingerprint_sha256
    capture.capture_completed_at = timezone.now()
    capture.save()
    audit.record(
        capture.requested_by,
        "tenant_migration.tenant_dump_captured",
        makerspace=capture.makerspace,
        target=capture,
        meta={
            "gate_owner_id": str(lease.owner_id),
            "gate_fencing_token": lease.fencing_token,
            "database_image_sha256": database_sha256,
            "object_ledger_sha256": object_ledger_sha256,
            "money_fingerprint_sha256": money_fingerprint_sha256,
        },
    )


@transaction.atomic
def _fail_capture(capture_id, exc, claimed=()):
    """Record the failure and end this capture's own write freeze in one transaction."""
    for lease in claimed:
        acquire_exclusive(lease.makerspace_id)
    detail = str(exc).strip()[:500] or type(exc).__name__
    changed = lock_audited_rows(TenantDumpCapture.objects.filter(pk=capture_id), role="lock_only").exclude(
        status=TenantDumpCapture.Status.CAPTURED
    ).update(
        status=TenantDumpCapture.Status.FAILED,
        refusal_code=exc.check if isinstance(exc, SourcePreflightError) else "capture_failed",
        refusal_detail=detail,
        updated_at=timezone.now(),
    )
    if changed:
        capture = TenantDumpCapture.objects.get(pk=capture_id)
        audit.record(
            capture.requested_by,
            "tenant_migration.tenant_dump_capture_failed",
            makerspace=capture.makerspace,
            target=capture,
            meta={"failure_detail": detail},
        )
    # Also after the lineage was saved: a captured copy never needs the space frozen.
    for lease in claimed:
        release_failed_run(lease)


def _storage_modes():
    return {
        "private": storage.ensure_versioning_or_quiescence(
            settings.AWS_STORAGE_BUCKET_NAME
        ),
        "public_image": storage.ensure_versioning_or_quiescence(
            settings.PUBLIC_IMAGE_BUCKET
        ),
    }
