"""Collision handlers and target-key generators for tenant materialization."""

from pathlib import PurePosixPath
from uuid import uuid4


def _renamed(folder, source_value):
    """A new name in the same folder as an upload of today, with the ending the stored file has.

    Which endings an upload may have is a setting of each server and changes with time. A file that is
    already stored travels whatever its ending is, in any case, or without one: asking the upload's own
    key maker here would stop a whole move over one old document.
    """
    return f"{folder}/{uuid4().hex}{PurePosixPath(str(source_value)).suffix}"


def _refuses_collision(handler):
    """Mark a handler that stops the import instead of minting a replacement value.

    A collision on one of these identities cannot happen between two deployments that
    pairing would allow to trade a tenant, so reaching one means an assumption broke.
    The marker lets a caller enumerate them without matching on function names.
    """
    handler.refuses_collision = True
    return handler


def evidence_key(row, target, _source_value):
    from apps.evidence.storage import evidence_object_key

    return evidence_object_key(target.pk, row["evidence_type"])


def certificate_key(row, target, _source_value):
    return f"event-certificates/{target.pk}/{row['serial']}.pdf"


@_refuses_collision
def refuse_certificate_serial_collision(row, target, source_value):
    raise RuntimeError(
        "An attendance-certificate serial collision cannot be regenerated because "
        "the serial is printed inside the immutable PDF."
    )


@_refuses_collision
def refuse_checkin_operation_collision(row, target, source_value):
    raise RuntimeError(
        "An immutable check-in operation UUID collision cannot be regenerated without "
        "breaking its audit provenance."
    )


def machine_document_key(row, target, source_value):
    return _renamed(f"machines/{target.pk}", source_value)


def service_file_key(row, target, _source_value):
    from apps.machines.service_storage import service_object_key

    context = row.get("service_request_id") or row.get("queue_id") or row["id"]
    return service_object_key(target.pk, context)


def maintenance_document_key(row, target, source_value):
    from apps.maintenance.models import MaintenanceLog

    machine_id = MaintenanceLog.objects.values_list("machine_id", flat=True).get(
        pk=row["log_id"]
    )
    return _renamed(f"machines/{target.pk}/{machine_id}/logs", source_value)


def application_file_key(row, target, _source_value):
    return f"application-files/{target.pk}/import-{uuid4().hex}"


def receipt_key(row, target, source_value):
    return _renamed(f"procurement/{target.pk}", source_value)


def warranty_document_key(row, target, source_value):
    return _renamed(f"warranty/{target.pk}", source_value)
