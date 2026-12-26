from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.accounts import rbac
from apps.machines.models import MachineDocument
from apps.machines.storage import document_download_name
from apps.makerspaces import limits
from apps.maintenance import storage
from apps.maintenance.models import MaintenanceLog, MaintenanceLogDocument
from apps.maintenance.services_shared import lock_machine, prepare_machine


def finalize_log_document(log, *, actor, object_key, original_filename=""):
    """Storage runs outside the machine lock; the short transaction checks authority and the key again.
    A crash before the row leaves the upload's reservation, whose expiry sweep deletes the object."""
    from apps.makerspaces.storage_reservations import object_operation

    machine = log.machine
    prepare_machine(machine, actor, manage=False)
    storage.assert_log_document_object_key(object_key, machine.makerspace_id, machine.pk)
    with object_operation(object_key):
        _require_unattached(object_key)
        try:
            storage.finalize_upload(object_key)
            result = storage.validate_log_document_object(object_key)
            with transaction.atomic():
                return _attach_log_document(log, actor, object_key, original_filename, result)
        except Exception:
            if not _attached(object_key):
                storage.cleanup_upload(object_key)
            raise


def _attached(object_key):
    return (MaintenanceLogDocument.objects.filter(object_key=object_key).exists()
            or MachineDocument.objects.filter(object_key=object_key).exists())


def _require_unattached(object_key):
    if _attached(object_key):
        raise ValidationError({"object_key": gettext("This document is already attached.")})


def _attach_log_document(log, actor, object_key, original_filename, result):
    machine = lock_machine(log.machine, actor)
    prepare_machine(machine, actor, manage=False)
    log = rbac.scope_by_makerspace(
        actor, MaintenanceLog.objects.select_for_update(), makerspace_field="machine__makerspace_id",
    ).get(
        pk=log.pk, machine=machine,
    )
    _require_unattached(object_key)
    limits.charge_upload(machine.makerspace, result.size, object_key=object_key)
    document = MaintenanceLogDocument.objects.create(
        log=log,
        object_key=object_key,
        size_bytes=result.size,
        content_type=result.content_type,
        uploaded_by=actor,
    )
    document.original_filename = document_download_name(
        object_key, original_filename or f"maintenance-log-{log.pk}-doc-{document.pk}",
    )
    document.save(update_fields=["original_filename"])
    record(
        actor,
        "maintenance.document_added",
        makerspace=machine.makerspace,
        target=document,
        meta={"log_id": log.pk, "machine_id": machine.pk, "size_bytes": result.size},
    )
    return document


@transaction.atomic
def delete_log_document(document, *, actor):
    machine = lock_machine(document.log.machine, actor)
    prepare_machine(machine, actor, manage=True)
    log = rbac.scope_by_makerspace(
        actor, MaintenanceLog.objects.select_for_update(), makerspace_field="machine__makerspace_id",
    ).get(
        pk=document.log_id, machine=machine,
    )
    document = rbac.scope_by_makerspace(
        actor, MaintenanceLogDocument.objects.select_for_update(), makerspace_field="log__machine__makerspace_id",
    ).get(
        pk=document.pk, log=log,
    )
    object_key = document.object_key
    size_bytes = document.size_bytes
    document_id = document.pk
    record(
        actor,
        "maintenance.document_deleted",
        makerspace=machine.makerspace,
        target=document,
        meta={
            "document_id": document_id,
            "log_id": log.pk,
            "machine_id": machine.pk,
            "size_bytes": size_bytes,
        },
    )
    document.delete()
    limits.free_storage(machine.makerspace, size_bytes)
    storage.delete_object(object_key)
