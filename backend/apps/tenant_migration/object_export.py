"""Capture the canonical tenant object closure into the encrypted archive tree."""

import hashlib
import json
from pathlib import Path

from django.conf import settings

from apps.backup import storage
from apps.backup.archive_pictures import copy_pictures
from apps.backup.lost_files import expects_no_file
from apps.makerspaces.storage_key_collectors import (
    collect_private_object_keys,
    collect_public_image_keys,
)
from apps.evidence.models import EvidenceObjectRetentionState
from apps.evidence.retention_objects import retention_object_states
from apps.evidence.storage import staging_key

from .missing_pictures import leave_out, space_pictures


#: ``retention_state`` of a record that travels without a file.
WITHOUT_FILE = ("expired", "never_uploaded")


class SourceMigrationObjectError(RuntimeError):
    def __init__(self, source_key, detail="could not be read"):
        self.source_key = source_key
        super().__init__(f"Source object {source_key!r} {detail}.")


def capture_tenant_objects(root, makerspace, storage_modes):
    root = Path(root)
    closures = (
        (
            "private",
            settings.AWS_STORAGE_BUCKET_NAME,
            collect_private_object_keys(makerspace, include_coordination=False),
        ),
        (
            "public_image",
            settings.PUBLIC_IMAGE_BUCKET,
            collect_public_image_keys(makerspace, include_coordination=False, account_held=True),
        ),
    )
    records = []
    source_keys = set()
    # Pictures first: the shorter they wait after the snapshot, the fewer have gone.
    pictures = space_pictures(makerspace.pk) & set(closures[1][2])
    missing = copy_pictures(pictures, lambda key: records.append(
        _copy(root, *closures[1][:2], key, storage_modes, picture=True)))
    evidence_states = retention_object_states(makerspace)
    for bucket_kind, bucket, keys in closures:
        for source_key in sorted(keys):
            if source_key in source_keys:
                raise SourceMigrationObjectError(
                    source_key, "is referenced from more than one bucket"
                )
            source_keys.add(source_key)
            retention = evidence_states.get(source_key)
            if retention and retention["status"] == EvidenceObjectRetentionState.Status.EXPIRING:
                raise SourceMigrationObjectError(
                    source_key, "is currently being expired; retry after the sweep"
                )
            if retention and retention["status"] == EvidenceObjectRetentionState.Status.CLEANING:
                raise SourceMigrationObjectError(
                    source_key, "is being cleaned as an abandoned upload; retry after the sweep"
                )
            unusable = bool(retention) and retention["status"] == EvidenceObjectRetentionState.Status.UNUSABLE
            if unusable or (retention and retention["status"] == EvidenceObjectRetentionState.Status.EXPIRED):
                # An unusable photo travels like an expired one: its row and reason, without the refused file.
                # Only an expired one promises that its file is gone here.
                try:
                    if not unusable:
                        storage.assert_object_absent(bucket, source_key)
                        storage.assert_object_absent(bucket, staging_key(source_key))
                except Exception as exc:
                    raise SourceMigrationObjectError(
                        source_key, "is marked expired but bytes still exist"
                    ) from exc
                records.append(
                    {
                        "bucket_kind": bucket_kind,
                        "source_key": source_key,
                        "size": 0,
                        "sha256": "",
                        "version_id": None,
                        "content_type": "",
                        "retention_state": "expired",
                        "object_expired_at": (retention["object_expired_at"] or retention["updated_at"]).isoformat(),
                        "expired_size_bytes": retention["expired_size_bytes"],
                    }
                )
                continue
            if bucket_kind == "public_image" and source_key in pictures:
                continue
            try:
                records.append(_copy(root, bucket_kind, bucket, source_key, storage_modes))
            except SourceMigrationObjectError as exc:
                gone = isinstance(exc.__cause__, storage.BackupObjectMissing)
                if not (gone and expects_no_file(bucket_kind, source_key)):
                    raise
                # A cancelled upload or a removed file: the record moves alone, and the import names it.
                records.append({"bucket_kind": bucket_kind, "source_key": source_key, "size": 0, "sha256": "",
                                "version_id": None, "content_type": "", "retention_state": "never_uploaded",
                                "object_expired_at": "", "expired_size_bytes": None})
    records.sort(key=lambda record: (record["bucket_kind"], record["source_key"]))
    manifest_path = root / "objects" / "manifest.jsonl"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    if missing:
        leave_out(root, missing)
    with manifest_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")))
            handle.write("\n")
    return records


def _copy(root, bucket_kind, bucket, source_key, storage_modes, *, picture=False):
    """One file into the archive tree. A missing ``picture`` is told apart, for ``copy_pictures``."""
    destination = root / object_member_path(bucket_kind, source_key)
    try:
        # There is no ObjectVersion ledger yet. Even for a versioned bucket,
        # Phase 5A's versioned GET pins the current version while the source is
        # quiesced. If a ledger is added, capture must read its recorded version
        # id instead of relying on quiescence to identify the intended head.
        captured = storage.download_object(
            bucket,
            source_key,
            destination,
            versioned=storage_modes[bucket_kind] == "versioned",
        )
    except Exception as exc:
        if picture and isinstance(exc, storage.BackupObjectMissing):
            raise
        raise SourceMigrationObjectError(source_key, "is missing or unreadable") from exc
    return {
        "bucket_kind": bucket_kind,
        "source_key": source_key,
        "size": captured["size"],
        "sha256": captured["sha256"],
        "version_id": captured["version_id"] or None,
        "content_type": captured.get("content_type") or "",
    }


def object_member_path(bucket_kind, source_key):
    directory = "private" if bucket_kind == "private" else "public"
    opaque = hashlib.sha256(source_key.encode("utf-8")).hexdigest()
    return Path("objects", directory, opaque)
