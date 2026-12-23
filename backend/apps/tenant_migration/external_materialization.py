"""Persist typed cross-tenant snapshots after their local anchors exist."""

from itertools import chain

from django.apps import apps
from django.core.exceptions import ValidationError

from .models import ExternalTenantReference
from .schemas import validate_snapshot
from .insertion_errors import ArchiveFormatError, PrimaryKeyMapUnavailable
from .purged_payment_subjects import marker_records

_REQUIRED_FIELDS = (
    "source_model_label", "source_object_id", "field_name", "snapshot",
    "target_model_label", "target_object_id",
)


def materialize_external_references(archive, job, target, pk_map, *, batch_size=500):
    pending = []
    inserted = 0
    for record in chain(archive.json_lines("migration/external_references.jsonl"), marker_records(archive)):
        for field in _REQUIRED_FIELDS:
            if not isinstance(record, dict) or field not in record:
                raise ArchiveFormatError(f"Missing external reference field {field}.")
        for field in ("source_model_label", "field_name", "target_model_label"):
            if not isinstance(record[field], str):
                raise ArchiveFormatError(f"Invalid external reference field {field}.")
        try:
            validate_snapshot(record["source_model_label"], record["field_name"], record["snapshot"])
        except (ValidationError, TypeError, ValueError, LookupError) as exc:
            raise ArchiveFormatError("Invalid external reference field snapshot.") from exc
        target_label = record["target_model_label"]
        if target_label and target_label.count(".") != 1:
            raise ArchiveFormatError("Invalid external reference field target_model_label.")
        target_id = ""
        try:
            if target_label:
                target_id = str(pk_map.lookup(apps.get_model(target_label), record["target_object_id"]))
        except (LookupError, PrimaryKeyMapUnavailable):
            pass  # The local target no longer exists. Keep the external snapshot.
        except (ValidationError, TypeError, ValueError) as exc:
            raise ArchiveFormatError("Invalid external reference field target_object_id.") from exc
        if not target_id:
            target_label = ""
        pending.append(
            ExternalTenantReference(
                makerspace=target,
                source_archive_digest=job.source_archive_digest,
                source_model_label=record["source_model_label"],
                source_object_id=str(record["source_object_id"]),
                field_name=record["field_name"],
                target_model_label=target_label,
                target_object_id=target_id,
                snapshot=record["snapshot"],
            )
        )
        if len(pending) == batch_size:
            ExternalTenantReference.objects.bulk_create(pending)
            inserted += len(pending)
            pending.clear()
    if pending:
        ExternalTenantReference.objects.bulk_create(pending)
        inserted += len(pending)
    return inserted
