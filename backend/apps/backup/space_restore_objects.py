"""Object bytes across a per-space restore, after the database transaction commits.

Archived bytes come back under their ORIGINAL keys (identity, like the rows): a key whose
live bytes already match is left alone, a missing or different one is re-uploaded through
private staging and verified. Only after every archived object is verified are the
objects that only removed rows referenced deleted -- never the other way round.
Evidence photos are kept as rows, so their bytes are never in the removed set.
"""

import uuid

from django.apps import apps
from django.utils import timezone

from apps.tenant_migration import object_storage
from apps.tenant_migration.object_storage import TenantObjectStorageError
from apps.tenant_migration.stored_types import stored_type

from .archive_objects import collect_model_objects
from .build_errors import BackupBuildError
from .digests import sha256_file
from .object_ownership_registry import FIELD_OBJECT_RULES, ReferencePolicy
from .object_reference_retention import RetentionProjection, adapter_for
from .slice_rows import SLICE_ROW_SPECS
from .space_restore_org_cards import left_out_files
from .space_restore_plan import KEPT_LIVE, SpaceRestoreError, live_queryset, restorable_labels


def named_files(makerspace_id):
    """``(wanted, resting)``: the (bucket kind, key) pairs that the space's live dataset rows name now.

    ``resting`` are files a restore leaves to their own clean-up: one past its deadline, one being cleaned up, one not
    accepted yet. A backup refuses to run beside those; a restore whose rows are back must go on with the others
    (aud-security r6 R1). A file whose retention ended is in neither set: an older backup must not bring it back.
    """
    from apps.makerspaces.models import Makerspace

    result, resting = {"private": {}, "public_image": {}}, set()
    for label in (*restorable_labels(), *KEPT_LIVE):
        model, rows = apps.get_model(label), live_queryset(label, makerspace_id)
        if any(rule.retention_aware for rule in _rules_of(label)):
            _collect_kept_for_a_time(rows, label, result, resting)
        else:
            collect_model_objects(rows, model, result)
    collect_model_objects(Makerspace.objects.filter(pk=makerspace_id), Makerspace, result)
    return {(kind, key) for kind, keys in result.items() for key in keys}, resting


def referenced_keys(makerspace_id):
    """The files a restore wants in the store."""
    return named_files(makerspace_id)[0]


def _rules_of(label):
    return [rule for rule in FIELD_OBJECT_RULES
            if rule.model_label == label and rule.policy != ReferencePolicy.COORDINATION_ONLY]


def _collect_kept_for_a_time(rows, label, result, resting):
    now = timezone.now()
    for rule in _rules_of(label):
        adapter, kind = adapter_for(rule), rule.bucket.value
        columns = dict.fromkeys((rule.field_name, *(adapter.query_fields if adapter else ())))
        for row in rows.values(*columns).iterator(chunk_size=500):
            key = row[rule.field_name]
            if not key:
                continue
            try:
                facts = adapter.project(row, now) if adapter else RetentionProjection()
            except BackupBuildError:
                resting.add((kind, str(key)))
                continue
            if not facts.capture:
                resting.add((kind, str(key)))
            elif facts.retention_state != "expired":
                result[kind][str(key)] = {}


def validate_archive_objects(archive):
    required = set()
    seen = set()
    for item in archive.objects():
        archive.object_path(item)
        identity = (item["bucket_kind"], item["key"])
        if identity in seen:
            raise SpaceRestoreError("archive_unreadable", "The archive contains a duplicate object locator.")
        seen.add(identity)
        if item.get("retention_state") != "expired":
            required.add(identity)
    required -= left_out_files(archive)
    for rule in FIELD_OBJECT_RULES:
        if not required:
            return
        if rule.model_label not in SLICE_ROW_SPECS or rule.policy == ReferencePolicy.COORDINATION_ONLY:
            continue
        for row in archive.rows(rule.model_label):
            fields = row["fields"]
            key = fields.get(rule.field_name)
            if isinstance(key, str) and key:
                required.discard((rule.bucket_for(fields), key))
    if required:
        raise SpaceRestoreError("archive_unreadable", "Some archived files have no matching archived row.")


def restore_objects(archive, operation_id, *, allowed_keys=None, tolerated=()):
    """Bring the archived bytes back; ``allowed_keys`` are those a row names now, so nothing else is uploaded.

    ``tolerated`` are files the backup does not hold intact and the restore goes on without (decision 2456):
    the store's own copy, whatever it is, is neither overwritten nor deleted.
    """
    skip = {tuple(file) for file in tolerated}
    restored = verified = 0
    archived = set()
    left_out = left_out_files(archive)
    for item in archive.objects():
        kind, key = item["bucket_kind"], item["key"]
        if (kind, key) in left_out or allowed_keys is not None and (kind, key) not in allowed_keys:
            continue
        archived.add((kind, key))
        if item.get("retention_state") == "expired":
            continue
        if stored_matches(kind, key, item["sha256"]):
            verified += 1
            continue
        path = archive.object_path(item)
        if (kind, key) in skip and (not path.is_file() or sha256_file(path) != item["sha256"]):
            continue
        if not path.is_file():
            raise SpaceRestoreError("archive_unreadable", f"Archived object {key!r} is missing.")
        if sha256_file(path) != item["sha256"]:
            raise SpaceRestoreError("object_verification_failed", f"Archived object {key!r} did not verify.")
        staging = f"space-restores/{operation_id}/{uuid.uuid4().hex}"
        object_storage.upload_staged(staging, path)
        try:
            object_storage.copy_from_staging(staging, kind, key, stored_type(kind, key, item.get("content_type")))
        finally:
            object_storage.delete_object("private", staging)
        if not stored_matches(kind, key, item["sha256"]):
            raise SpaceRestoreError("object_verification_failed", f"Restored object {key!r} did not verify.")
        restored += 1
    return {"objects_verified": verified, "objects_restored": restored, "archived": archived}


def delete_unreferenced(before, after):
    """Delete bytes only removed rows referenced; answer the counts and the files that could not be deleted.

    A file that any other row names stays: an account's picture or project, another space's file (aud-security r5 R1).
    """
    from apps.makerspaces.purge_object_references import held_objects

    unused = before - after
    held = held_objects({(object_storage.bucket_name(kind), key) for kind, key in unused})
    deleted, failed = 0, set()
    for kind, key in sorted(unused):
        if (object_storage.bucket_name(kind), key) in held:
            continue
        try:
            object_storage.delete_object(kind, key)
            deleted += 1
        except TenantObjectStorageError:
            failed.add((kind, key))
    return {"objects_deleted": deleted, "object_deletes_failed": len(failed)}, failed


def stored_matches(kind, key, sha256):
    if not object_storage.object_exists(kind, key):
        return False
    return object_storage.digest_object(kind, key)[1] == sha256
