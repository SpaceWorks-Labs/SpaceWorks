"""Atomic result receipt + command update: a matching replay cannot queue twice."""
from django.utils.translation import gettext
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.devices.errors_labels import LabelConflict, LabelGone
from apps.devices.label_access import locked_batch, locked_label_device, owned_label, require_label_binding
from apps.devices.models import Device, DeviceCommand, LabelPrintCommand, LabelPrintResult
from apps.devices.report_replay import resolve_report_replay, scoped_receipt, validation_before_lookup
from apps.devices.serializers_labels import LabelResultSerializer, RESULT_MESSAGES
from apps.devices.services_label_events import record
from apps.devices.services_commands import retry_at


def report_result(principal, label_id, *, operation_id, outcome, result_code, now=None):
    return report_payload(principal, label_id, {
        "operation_id": operation_id, "outcome": outcome, "result_code": result_code},
        now=now, conceal_previous_key=False)


def report_payload(principal, label_id, data, *, now=None, conceal_previous_key=True):
    validator = LabelResultSerializer(data=data)
    validator.validate_storable(data)
    with transaction.atomic(), validation_before_lookup(
        lambda: validator.is_valid(raise_exception=True), admission_errors=(PermissionDenied,),
    ) as require_valid:
        makerspace, device = locked_label_device(principal)
        label, command = owned_label(device, label_id, allow_result_replay=True, conceal=conceal_previous_key)
        if device.kind == Device.Kind.ADAPTER:
            require_label_binding(device, label)
        batch = locked_batch(label, device, check_contents=False)
        # An archived or removed batch is gone only for a fresh result of an open command (410, released label printers).
        operation_id = None
        if isinstance(data, dict):
            try:
                operation_id = validator.fields["operation_id"].run_validation(data.get("operation_id"))
            except ValidationError:
                pass  # Report a malformed identity through the full serializer for a fresh result.
        receipts = LabelPrintResult.objects.filter(makerspace=makerspace, operation_id=operation_id)
        # A stored result of an archived batch still replays (released label printers); a removed batch stays hidden.
        removed = batch is None and label.batch_id is None
        stored = not removed and operation_id is not None and receipts.filter(label_command=label).exists()
        if batch is None and not stored and (command.status != DeviceCommand.Status.ACKNOWLEDGED
                                             or label.result != LabelPrintCommand.Result.PENDING):
            raise NotFound()

        def current(rechecking):
            if removed or command.status == DeviceCommand.Status.CANCELLED or operation_id is None:
                return None
            return scoped_receipt(receipts.filter(label_command=label), rechecking)

        def replay(previous):
            if data.keys() - validator.fields.keys() or (previous.outcome, previous.result_code) != (
                data.get("outcome"), data.get("result_code")
            ):
                raise LabelConflict(gettext("Operation ID has already been used for another payload."))
            return previous

        def validate(*, recovering):
            if recovering:
                fresh = LabelResultSerializer(data=data)
                fresh.is_valid(raise_exception=True)
                payload = fresh.validated_data
            else:
                require_valid()
                payload = validator.validated_data
            if batch is None and label.batch_id is not None and receipts.exists():
                raise NotFound()  # an archived batch says nothing about a key another label used
            if device.kind == Device.Kind.LABEL_PRINTER and receipts.filter(
                label_command__device=device, label_command__command__device_key_version=device.key_version,
                label_command__batch__status="printed",
            ).exclude(label_command=label).exists():
                raise LabelConflict(gettext("Operation ID has already been used for another payload."))
            if command.status != DeviceCommand.Status.ACKNOWLEDGED:
                raise LabelConflict(gettext("Command must be acknowledged and not cancelled."))
            if label.result in (LabelPrintCommand.Result.SUCCEEDED, LabelPrintCommand.Result.FAILED):
                raise LabelConflict(gettext("A terminal command cannot accept another result."))
            if batch is not None and batch.items.count() != label.item_count_snapshot:
                raise ValidationError(gettext("Label batch contents changed."))
            return payload

        def resolve(*, recovering=False):
            if recovering:
                validator.validate_storable(data)
                command.refresh_from_db()
                label.refresh_from_db()
            return resolve_report_replay(current=current, replay=replay, validate=lambda: validate(recovering=recovering),
                                         recovering=recovering, reserved=receipts.exists)

        repeated, payload = resolve()
        if repeated:
            return payload
        if batch is None:
            from apps.devices.services_label_delivery import cancel_label
            cancel_label(makerspace, device, command, label=label)
        else:
            try:
                with transaction.atomic():
                    return _store_result(makerspace, device, command, label, payload, now or timezone.now())
            except IntegrityError as exc:
                if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "label_operation_unique":
                    raise
                return resolve(recovering=True)[1]
    raise LabelGone()


def _store_result(makerspace, device, command, label, payload, now):
    operation_id, outcome, result_code = (payload[key] for key in ("operation_id", "outcome", "result_code"))
    result = outcome
    if outcome == LabelPrintCommand.Result.RETRYABLE_FAILED:
        if command.attempts >= settings.DEVICE_COMMAND_MAX_ATTEMPTS:
            result = LabelPrintCommand.Result.FAILED
        else:
            command.status = DeviceCommand.Status.QUEUED
            command.next_attempt_at = retry_at(now, command.attempts)
            command.lease_token_digest = None
            command.lease_expires_at = None
            command.acknowledged_at = None
    if result == LabelPrintCommand.Result.FAILED:
        command.status = DeviceCommand.Status.DELIVERY_FAILED
    command.last_error_code = "" if result == "succeeded" else result_code
    command.save(update_fields=["status", "next_attempt_at", "lease_token_digest",
        "lease_expires_at", "acknowledged_at", "last_error_code", "updated_at"])
    label.result = result
    label.result_code = result_code
    label.result_message = RESULT_MESSAGES[result_code]
    label.completed_at = now if result in ["succeeded", "failed"] else None
    label.save(update_fields=["result", "result_code", "result_message", "completed_at"])
    receipt = LabelPrintResult.objects.create(makerspace=makerspace, label_command=label,
        operation_id=operation_id, outcome=outcome, result_code=result_code,
        response_result=result, response_command_status=command.status,
        response_completed_at=label.completed_at)
    action = {"succeeded": "label_command_succeeded", "failed": "label_command_failed",
              "retryable_failed": "label_command_retry_scheduled"}[result]
    record(makerspace, device, action, label, command, operation_id=operation_id)
    return receipt
