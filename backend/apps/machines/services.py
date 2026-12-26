"""Audited workflow services for machine mutations."""
from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit.services import record
from apps.core.lock_order import lock_audited_rows, lock_makerspace, lock_makerspaces
from apps.inventory import public_image_storage
from apps.machines import access, storage
from apps.machines.models import (
    Machine, MachineDocument, MachineErrorLog, MachineOperator, MachineServiceRequest, MachineUsageEntry,
)
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module, require_module_locked


def _retired(machine):
    if not machine.is_active:
        from apps.machines.service_errors import MachineRetired  # decision 1136: one typed 409 for every writer
        raise MachineRetired()


def _audit(machine, actor, action, meta=None):
    return record(actor, action, makerspace=machine.makerspace, target=machine, target_type="machine",
                  meta=meta or {})


@transaction.atomic
def set_status(machine, actor, status, *, reason="", expected_back_at=None):
    if status not in Machine.Status.values:
        raise ValidationError({"status": gettext("Invalid machine status.")})
    _retired(machine)
    lock_makerspaces((machine.makerspace_id,), role="write", serialize=True)  # ending live sessions needs this strength
    machine = lock_audited_rows(Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id), role="write").get()
    _retired(machine)
    from .status_tracking import change_status, require_no_running_job
    if status != Machine.Status.RUNNING:
        require_no_running_job(machine)
    machine.affected_bookings = change_status(machine, status, source="manual", actor=actor, reason=reason, expected_back_at=expected_back_at)  # F1
    return machine


@transaction.atomic
def log_usage(machine, actor, hours, note="", *, member=None, started_at=None):
    _retired(machine)
    if hours <= 0:
        raise ValidationError({"hours": gettext("Hours must be greater than zero.")})
    machine = lock_audited_rows(Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id), role="write").get()
    _retired(machine)
    from .usage_attribution import validate_attribution
    member = validate_attribution(machine, member, started_at)
    entry = MachineUsageEntry.objects.create(
        member=member, started_at=started_at,
        machine=machine,
        hours=hours,
        source=MachineUsageEntry.Source.MANUAL,
        note=note,
        logged_by=actor,
    )
    _audit(machine, actor, "machine.usage_logged", {"hours": str(hours), "note": note})
    return entry


def machine_usage_total(machine):
    from apps.machines.usage_totals import annotate_machine_usage

    machines = Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id)
    return annotate_machine_usage(machines).values_list("usage_total", flat=True).get()


@transaction.atomic
def update_image(machine, actor, object_key):
    space = lock_makerspace(machine.makerspace_id, role="write", no_key=True)
    machine = Machine.objects.select_for_update(of=("self",)).get(pk=machine.pk, makerspace=space)
    machine.makerspace = space
    _retired(machine)
    old_key = machine.image_key
    if object_key and object_key != old_key and public_image_storage.public_image_key_in_use(
        machine.makerspace_id,
        object_key,
        machine_id=machine.pk,
    ):
        raise ValidationError({"object_key": gettext("This image is already in use.")})
    if old_key and old_key != object_key:
        public_image_storage.release_public_image_on_commit(machine.makerspace, old_key)
    machine.image_key = object_key
    machine.save(update_fields=["image_key", "updated_at"])
    _audit(machine, actor, "machine.image_updated")
    return machine


@transaction.atomic
def remove_image(machine, actor):
    space = lock_makerspace(machine.makerspace_id, role="write", no_key=True)
    machine = Machine.objects.select_for_update(of=("self",)).get(pk=machine.pk, makerspace=space)
    machine.makerspace = space
    _retired(machine)
    if machine.image_key:
        public_image_storage.release_public_image_on_commit(
            machine.makerspace, machine.image_key
        )
    machine.image_key = ""
    machine.save(update_fields=["image_key", "updated_at"])
    _audit(machine, actor, "machine.image_removed")
    return machine


@transaction.atomic
def assign_operator(machine, actor, user, access_level):
    _retired(machine)
    if access_level not in MachineOperator.AccessLevel.values:
        raise ValidationError({"access_level": gettext("Invalid operator access level.")})
    space = lock_makerspace(machine.makerspace_id, role="write", no_key=True)
    machine = Machine.objects.select_for_update().get(pk=machine.pk, makerspace=space)
    _retired(machine)
    if not access.is_active_member(user, machine.makerspace_id):
        raise ValidationError({"user": gettext("User is not an active makerspace member.")})
    existing = MachineOperator.objects.filter(machine=machine, user=user).first()
    existing_level = existing.access_level if existing else None
    if not access.can_assign_operator(
        actor,
        machine,
        target_level=access_level,
        existing_level=existing_level,
    ):
        raise PermissionDenied()
    row, created = MachineOperator.objects.update_or_create(
        machine=machine,
        user=user,
        defaults={"access_level": access_level, "assigned_by": actor},
    )
    from .authority_notices import changed
    changed(machine, actor, user, existing_level, access_level)
    action = "machine.operator_assigned" if created else "machine.operator_updated"
    _audit(
        machine,
        actor,
        action,
        {"user_id": user.pk, "access_level": access_level, "old_access_level": existing_level},
    )
    return row


@transaction.atomic
def remove_operator(machine, actor, user):
    _retired(machine)
    space = lock_makerspace(machine.makerspace_id, role="write", no_key=True)
    machine = Machine.objects.select_for_update().get(pk=machine.pk, makerspace=space)
    _retired(machine)
    row = MachineOperator.objects.filter(machine=machine, user=user).first()
    if row is None:
        return
    if not access.can_assign_operator(
        actor,
        machine,
        target_level=row.access_level,
        existing_level=row.access_level,
    ):
        raise PermissionDenied()
    access_level = row.access_level
    row.delete()
    from .authority_notices import changed
    changed(machine, actor, user, access_level, None)
    _audit(
        machine,
        actor,
        "machine.operator_removed",
        {"user_id": user.pk, "access_level": access_level},
    )


def _require_no_live_work(machine):
    from django.utils import timezone
    from apps.machines.service_errors import MachineHasLiveWork
    from apps.separability.registry import runtime_active
    from .status_tracking import assigned_jobs
    booking_ids = []
    if runtime_active("bookings"):
        from apps.bookings.models import Booking
        booking_ids = list(Booking.objects.filter(
            space__machine_id=machine.pk, status__in=(Booking.Status.PENDING, Booking.Status.CONFIRMED),
            ends_at__gt=timezone.now()).order_by("starts_at", "pk").values_list("pk", flat=True)[:20])
    request_ids = list(assigned_jobs(machine).filter(
        status__in=(MachineServiceRequest.Status.ACCEPTED, MachineServiceRequest.Status.IN_PROGRESS),
    ).order_by("pk").values_list("pk", flat=True)[:20])
    if booking_ids or request_ids:
        raise MachineHasLiveWork(booking_ids, request_ids)


@transaction.atomic
def retire_machine(machine, actor):
    if not access.can_retire_machine(actor, machine):
        raise PermissionDenied()
    lock_makerspaces((machine.makerspace_id,), role="write", serialize=True)  # as in set_status
    machine = lock_audited_rows(Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id), role="write").get()
    if machine.is_active:
        _require_no_live_work(machine)  # decision 1124
    old_status, machine.is_active = machine.status, False
    from .status_tracking import change_status
    change_status(machine, Machine.Status.OFFLINE, source="retire", actor=actor, extra_fields=("is_active",))
    _audit(machine, actor, "machine.retired", {"old_status": old_status})
    return machine


@transaction.atomic
def unretire_machine(machine, actor):
    if not access.can_unretire_machine(actor, machine):
        raise PermissionDenied()
    space = require_module_locked(machine.makerspace, "machines")
    machine = Machine.objects.select_for_update().get(pk=machine.pk, makerspace=space)
    if machine.is_active:
        return machine
    limits.check_quota(machine.makerspace, "machines", adding=1)
    machine.is_active = True
    machine.save(update_fields=["is_active", "updated_at"])
    _audit(machine, actor, "machine.unretired")
    return machine


@transaction.atomic
def log_error(machine, actor, severity, message):
    _retired(machine)
    if severity not in MachineErrorLog.Severity.values:
        raise ValidationError({"severity": gettext("Invalid error severity.")})
    machine = lock_audited_rows(Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id), role="write").get()
    _retired(machine)
    row = MachineErrorLog.objects.create(
        machine=machine,
        severity=severity,
        message=message,
        logged_by=actor,
    )
    _audit(machine, actor, "machine.error_logged", {"severity": severity})
    return row


def attach_document(machine, actor, object_key, doc_type, original_filename):
    """Storage runs outside the space lock. A crash before the row leaves the upload's reservation, whose
    expiry sweep deletes the object."""
    from django.conf import settings
    from apps.makerspaces.storage_reservations import object_operation

    if doc_type not in MachineDocument.DocType.values:
        raise ValidationError({"doc_type": gettext("Invalid machine document type.")})
    storage.assert_machine_object_key_for_makerspace(object_key, machine.makerspace_id)
    require_module(machine.makerspace, "machines")
    _retired(machine)
    with object_operation(object_key):
        if storage.document_key_attached(object_key, machine.makerspace_id):
            raise ValidationError(gettext("Evidence already used."))
        storage.finalize_upload(object_key, settings.MACHINE_DOC_MAX_BYTES)
        result = storage.validate_machine_object(object_key)
        with transaction.atomic():
            space = require_module_locked(machine.makerspace_id, "machines")
            machine = Machine.objects.select_for_update(of=("self",)).get(pk=machine.pk, makerspace=space)
            _retired(machine)
            if storage.document_key_attached(object_key, space.pk):
                raise ValidationError(gettext("Evidence already used."))
            limits.charge_upload(machine.makerspace, result.size, object_key=object_key)
            doc = MachineDocument.objects.create(
                machine=machine,
                doc_type=doc_type,
                object_key=object_key,
                original_filename=original_filename,
                content_type=result.content_type,
                size_bytes=result.size,
                uploaded_by=actor,
            )
            _audit(machine, actor, "machine.document_added",
                   {"document_id": doc.pk, "doc_type": doc_type, "object_key": object_key})
            return doc


def remove_document(machine, actor, document):
    from apps.makerspaces.storage_reservations import object_operation, deletion_claim, claimed_receipt

    # Fetch the canonical key before taking the per-object fence.
    found = MachineDocument.objects.filter(pk=document.pk, machine_id=machine.pk).first()
    if found is None:
        return
    with object_operation(found.object_key):
        with transaction.atomic():
            space = lock_makerspace(machine.makerspace_id, role="write")
            require_module_locked(space, "machines")
            found = MachineDocument.objects.select_for_update().filter(pk=found.pk, machine_id=machine.pk).first()
            if found is None:
                return
            receipt, version = deletion_claim(
                space, found.object_key, found.size_bytes, charged=True, bounded_upload=True)
        # No tenant or document row lock is held during provider enumeration/deletion.
        if storage.delete_object(found.object_key) is not None:
            raise storage.StorageUnavailable
        with transaction.atomic():
            space = lock_makerspace(machine.makerspace_id, role="write")
            require_module_locked(space, "machines")
            fresh = MachineDocument.objects.select_for_update().filter(pk=found.pk, machine_id=machine.pk).first()
            receipt = claimed_receipt(receipt, version)
            if (fresh is None or receipt is None or fresh.object_key != found.object_key
                    or fresh.size_bytes != found.size_bytes):
                return
            limits.free_storage(space, fresh.size_bytes)
            receipt.released, receipt.cleaning = True, False
            receipt.save(update_fields=["released", "cleaning"])
            document_id = fresh.pk
            fresh.delete()
            _audit(machine, actor, "machine.document_removed",
                   {"document_id": document_id, "object_key": found.object_key})
