"""Stage, promote, checksum, and roll back imported tenant objects."""

from dataclasses import dataclass
import hashlib
import hmac

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.makerspaces import limits

from .insertion_errors import ImportVerificationError
from .models_import_objects import TenantImportObject
from .object_export import WITHOUT_FILE, object_member_path
from .object_manifest import _manifest_records, _verify_local_member
from .object_promotion import promote_import_objects
from . import object_storage


@dataclass(frozen=True)
class ObjectImportPlan:
    target_keys: dict[str, str]
    staged: int
    regenerated: int
    regenerated_keys: dict[str, str]


def prepare_import_objects(archive, job):
    records = _manifest_records(archive.root)
    target_keys = {}
    regenerated = 0
    regenerated_keys = {}
    for record in records:
        if record.get("retention_state") in WITHOUT_FILE:
            target_key, changed = object_storage.choose_target_key(
                record["bucket_kind"], record["source_key"], job.pk
            )
            target_keys[record["source_key"]] = target_key
            regenerated += changed
            if changed:
                regenerated_keys[record["source_key"]] = target_key
            continue
        existing = TenantImportObject.objects.filter(
            job=job, source_key=record["source_key"]
        ).first()
        if existing is not None:
            _require_matching_journal(existing, record)
            target_keys[record["source_key"]] = existing.target_key
            regenerated += existing.target_key != existing.source_key
            if existing.target_key != existing.source_key:
                regenerated_keys[existing.source_key] = existing.target_key
            continue
        member = archive.root / object_member_path(
            record["bucket_kind"], record["source_key"]
        )
        _verify_local_member(member, record)
        staging_key = _staging_key(job.pk, record["source_key"])
        target_key, changed = object_storage.choose_target_key(
            record["bucket_kind"], record["source_key"], job.pk
        )
        object_storage.upload_staged(staging_key, member)
        staged_size, staged_sha = object_storage.digest_object("private", staging_key)
        if staged_size != record["size"] or not hmac.compare_digest(
            staged_sha, record["sha256"]
        ):
            object_storage.delete_object("private", staging_key)
            raise ImportVerificationError(
                f"Staged object checksum mismatch for {record['source_key']!r}."
            )
        try:
            # A savepoint keeps a concurrent unique-key loss from breaking the
            # caller's transaction before we can adopt the winning journal row.
            with transaction.atomic():
                TenantImportObject.objects.create(
                    job=job,
                    bucket_kind=record["bucket_kind"],
                    source_key=record["source_key"],
                    staging_key=staging_key,
                    target_key=target_key,
                    size=record["size"],
                    sha256=record["sha256"],
                    content_type=record["content_type"],
                )
        except IntegrityError:
            existing = TenantImportObject.objects.filter(
                job=job, source_key=record["source_key"],
            ).first()
            if existing is None:
                raise
            _require_matching_journal(existing, record)
            target_key = existing.target_key
            changed = target_key != existing.source_key
        target_keys[record["source_key"]] = target_key
        regenerated += changed
        if changed:
            regenerated_keys[record["source_key"]] = target_key
    live_records = [row for row in records if row.get("retention_state") not in WITHOUT_FILE]
    _audit_staged(job, len(live_records), live_records)
    return ObjectImportPlan(
        target_keys, len(live_records), regenerated, regenerated_keys
    )


def records_without_a_file(root):
    """The records that moved alone (never uploaded, or their file removed), for the import report."""
    return [{"bucket_kind": row["bucket_kind"], "key": row["source_key"]}
            for row in _manifest_records(root) if row.get("retention_state") == "never_uploaded"]


def mark_never_uploaded(target, records, target_keys):
    """A cancelled evidence upload arrives as a settled photo without a file, so nothing expects one (B1).

    Not ``unconsumed``: an archive never carries cleanup authority (docs/INVARIANTS.md).
    """
    from apps.evidence.models import EvidenceObjectRetentionState as State

    keys = [target_keys[record["key"]] for record in records if record["bucket_kind"] == "private"]
    for photo in target.evidence_photos.filter(object_key__in=keys):
        State.objects.get_or_create(
            evidence=photo, defaults={"status": State.Status.UNUSABLE, "last_error": "never_uploaded"})


def rollback_import_objects(job):
    rolled_back = 0
    for row in job.import_objects.exclude(
        state=TenantImportObject.State.ROLLED_BACK
    ).order_by("pk"):
        if row.claimed_at is not None or row.state in {
            TenantImportObject.State.PROMOTED,
            TenantImportObject.State.VERIFIED,
            TenantImportObject.State.FAILED,
        }:
            if not _named_by_another_import(row):
                object_storage.delete_object(row.bucket_kind, row.target_key)
        object_storage.delete_object("private", row.staging_key)
        if row.quota_charged_at is not None and job.target_makerspace_id:
            with transaction.atomic():
                target = lock_makerspace(job.target_makerspace_id, role="lock_only", no_key=True)
                # fix839: claim the refund with a conditional UPDATE so overlapping rollbacks credit once.
                claimed = TenantImportObject.objects.filter(
                    pk=row.pk, quota_charged_at__isnull=False).update(quota_charged_at=None)
                if claimed:
                    # The target is importing or aborted, and neither admits an ordinary write.
                    limits.release_storage_locked(target, row.size)
        TenantImportObject.objects.filter(pk=row.pk).update(
            state=TenantImportObject.State.ROLLED_BACK,
            quota_charged_at=None,
            updated_at=timezone.now(),
        )
        rolled_back += 1
    if rolled_back:
        _audit_rolled_back(job, rolled_back)
    return rolled_back


def _named_by_another_import(row):
    """A second import of the same source may have taken this key when the first try had deleted the file already."""
    return TenantImportObject.objects.filter(bucket_kind=row.bucket_kind, target_key=row.target_key).exclude(
        job_id=row.job_id).exclude(state=TenantImportObject.State.ROLLED_BACK).exists()


def delete_staging_objects(job):
    for row in job.import_objects.all().only("staging_key"):
        object_storage.delete_object("private", row.staging_key)


def _require_matching_journal(row, record):
    actual = (row.bucket_kind, row.size, row.sha256, row.content_type)
    expected = (
        record["bucket_kind"],
        record["size"],
        record["sha256"],
        record["content_type"],
    )
    if actual != expected or row.state == TenantImportObject.State.ROLLED_BACK:
        raise ImportVerificationError(
            f"Existing object journal conflicts with {record['source_key']!r}."
        )


def _staging_key(job_id, source_key):
    opaque = hashlib.sha256(source_key.encode("utf-8")).hexdigest()
    return f"tenant-imports/{job_id}/{opaque}"


def _aggregate_sha256(rows):
    checksums = sorted(
        row["sha256"] if isinstance(row, dict) else row.sha256 for row in rows
    )
    return hashlib.sha256("".join(checksums).encode("ascii")).hexdigest()


def _audit_staged(job, count, rows):
    audit.record(
        job.actor,
        "tenant_migration.objects_staged",
        makerspace=job.target_makerspace,
        target=job,
        meta={
            "job_id": str(job.pk),
            "object_count": count,
            "sha256": _aggregate_sha256(rows),
        },
    )


def _audit_rolled_back(job, count):
    audit.record(
        job.actor,
        "tenant_migration.objects_rolled_back",
        makerspace=job.target_makerspace,
        target=job,
        meta={
            "job_id": str(job.pk),
            "object_count": count,
            "sha256": _aggregate_sha256(()),
        },
    )
