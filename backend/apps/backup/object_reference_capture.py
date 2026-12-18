"""Snapshot enumeration for every typed Lane E object-reference surface."""

from django.apps import apps
from django.utils import timezone

from .object_reference_retention import RetentionProjection, adapter_for

from apps.backup.archive_objects import module_for_model
from apps.backup.main_projection_registry import RowDisposition, table_rules
from apps.backup.object_ownership import (
    MAIN_COMPONENT,
    ObjectOwnershipPlan,
    ObjectReference,
)
from apps.backup.object_ownership_registry import (
    AUDIT_META_OBJECT_MODULES,
    BucketRule,
    ReferencePolicy,
    validate_object_reference_registry,
)
from apps.backup.build_errors import BackupBuildError


def build_object_ownership_plan():
    capture_at = timezone.now()
    rules_by_model = {rule.model._meta.label: rule for rule in table_rules()}
    references = []
    for rule in validate_object_reference_registry():
        # Deployment-local cleanup locators cannot assert byte-retention state.
        # Canonical domain references independently supply live bytes or tombstones.
        if rule.model_label in {"makerspaces.StorageQuotaReservation", "makerspaces.TenantPurgeObjectReceipt"}:
            continue
        model = apps.get_model(rule.model_label)
        table_rule = rules_by_model[rule.model_label]
        owner_lookup = _owner_lookup(table_rule)
        query_fields = ["pk", rule.field_name]
        if rule.bucket == BucketRule.FROM_ROW:
            query_fields.append(rule.bucket_name_field or "bucket_kind")
        if owner_lookup and owner_lookup not in query_fields:
            query_fields.append(owner_lookup)
        if rule.coordination_path and rule.coordination_path not in query_fields:
            query_fields.append(rule.coordination_path)
        adapter = adapter_for(rule)
        if adapter:
            query_fields.extend(adapter.query_fields)
        query_fields = list(dict.fromkeys(query_fields))
        rows = model._base_manager.exclude(**{rule.field_name: ""}).values(*query_fields)
        if rule.model_label in {"events.EventCertificateArtwork", "events.EventCertificateLibraryArtwork"}:
            rows = rows.filter(promoted_at__isnull=False)
        for row in rows.iterator(chunk_size=500):
            # A NULL key column survives the exclude() above -- Django keeps NULL rows
            # out of an `exclude(field="")` -- and str(None) would enter the closure as
            # an object literally named "None" that no bucket holds. Only
            # bookings.BookableSpace.image_key is nullable today; the legacy closure in
            # archive_objects.collect_model_objects tests the raw value and skips it.
            raw_key = row[rule.field_name]
            if raw_key is None:
                continue
            key = str(raw_key)
            if not key:
                continue
            bucket = rule.bucket_for(row)
            if bucket not in {"private", "public_image"}:
                raise BackupBuildError("An object reference has an unsupported bucket kind.")
            owner_id = row.get(owner_lookup) if owner_lookup else None
            component = None if rule.policy == ReferencePolicy.COORDINATION_ONLY else MAIN_COMPONENT
            coordination_id = row.get(rule.coordination_path) if rule.coordination_path else None
            retention = adapter.project(row, capture_at) if adapter else RetentionProjection()
            if not retention.capture:
                continue
            expired_at = retention.object_expired_at
            references.append(ObjectReference(
                bucket_kind=str(bucket), object_key=key,
                site=f"{rule.model_label}:{row['pk']}:{rule.field_name}",
                candidate_owner=component,
                canonical_makerspace_id=owner_id,
                module_key=module_for_model(rule.model_label),
                coordination_policy=(
                    rule.coordination_reason
                    if rule.policy == ReferencePolicy.COORDINATION_ONLY
                    else (rule.coordination_reason if coordination_id else "")
                ),
                coordination_makerspace_id=coordination_id,
                retention_state=retention.retention_state,
                object_expired_at=(expired_at.isoformat() if expired_at else ""),
                expired_size_bytes=retention.expired_size_bytes,
                expected_size_bytes=retention.expected_size_bytes,
                expected_sha256=retention.expected_sha256,
            ))
    references.extend(_audit_meta_references())
    from .object_reference_certificates import certificate_snapshot_references
    references.extend(certificate_snapshot_references())
    return ObjectOwnershipPlan(references)


def _owner_lookup(table_rule):
    if table_rule.disposition != RowDisposition.COPY_TO_SLICE:
        return None
    path = table_rule.predicate.any_paths[0]
    return path if path in {"pk", "id"} else f"{path}_id"


def _audit_meta_references():
    AuditLog = apps.get_model("audit.AuditLog")
    result = []
    rows = AuditLog._base_manager.filter(meta__has_key="object_key").values("pk", "makerspace_id", "action", "meta")
    for row in rows.iterator(chunk_size=500):
        meta = row["meta"]
        if not isinstance(meta, dict) or "object_key" not in meta:
            continue
        module = AUDIT_META_OBJECT_MODULES.get(row["action"])
        if module is None:
            raise BackupBuildError(
                "AuditLog.meta contains an undeclared object-reference variant."
            )
        key = meta["object_key"]
        if not isinstance(key, str) or not key:
            raise BackupBuildError("AuditLog.meta object reference is malformed.")
        owner_id = row["makerspace_id"]
        result.append(ObjectReference(
            bucket_kind="private", object_key=key,
            site=f"audit.AuditLog:{row['pk']}:meta:{row['action']}.object_key",
            candidate_owner=None, canonical_makerspace_id=owner_id,
            module_key=module, coordination_policy="audit_history_reference",
            coordination_makerspace_id=owner_id,
        ))
    return result
