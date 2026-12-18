"""Hooks for 7b's generic delivery. Adapter state never owns a second lease protocol."""
from functools import partial

from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.devices.adapter_access import require_adapters
from apps.devices.errors_labels import LabelConflict, LabelGone
from apps.devices.label_access import locked_batch, owned_label, prints_labels, require_adapter, require_label_binding
from apps.devices.models import Device, DeviceCommand, LabelPrintCommand
from apps.devices.services_label_events import record
from apps.devices.services_locks import signed_read_admission
from apps.operations.qr_zip import build_batch_zip


def fail_label(makerspace, device, command, *, label=None, code="delivery_failed"):
    label = label or LabelPrintCommand.objects.select_for_update().filter(command=command).first()
    if label is not None and label.result not in ["succeeded", "failed"]:
        label.result = LabelPrintCommand.Result.FAILED
        label.result_code = code
        label.result_message = "Label delivery is no longer available."
        label.completed_at = timezone.now()
        label.save(update_fields=["result", "result_code", "result_message", "completed_at"])
        record(makerspace, device, "label_command_failed", label, command)


def cancel_label(makerspace, device, command, *, label=None, code="target_unavailable"):
    from apps.devices.models_commands import DeviceCommand

    command.status = DeviceCommand.Status.CANCELLED
    command.last_error_code = code
    command.lease_token_digest = None
    command.lease_expires_at = None
    command.save(update_fields=["status", "last_error_code", "lease_token_digest", "lease_expires_at", "updated_at"])
    fail_label(makerspace, device, command, label=label, code=code)


def lease_payload(label):
    return {"label_command_id": label.pk, "qr_batch_id": label.batch_id,
            "item_count": label.item_count_snapshot}


def _content_gate(makerspace_id, *, kind):
    require_adapter(makerspace_id)
    if kind == Device.Kind.ADAPTER:
        require_adapters(makerspace_id)


def command_content(principal, label_id, *, conceal_previous_key=False):
    error = None
    gate = partial(_content_gate, kind=principal.kind)
    kinds = (Device.Kind.LABEL_PRINTER, Device.Kind.ADAPTER)
    with signed_read_admission(principal, gate=gate, kinds=kinds, source_guard=True, writes=True) as device:
        makerspace = device.makerspace
        if not prints_labels(device):
            raise PermissionDenied(gettext("Device authorization is no longer active."))
        label, command = owned_label(device, label_id, allow_result_replay=True, conceal=conceal_previous_key)
        if device.kind == Device.Kind.ADAPTER:
            require_label_binding(device, label)
        batch = locked_batch(label, device, check_contents=False)
        if batch is None and (label.batch_id is not None or label.result != LabelPrintCommand.Result.PENDING):
            raise NotFound()
        if command.status != DeviceCommand.Status.ACKNOWLEDGED:
            raise LabelConflict(gettext("Command must be acknowledged and not cancelled."))
        if label.result in ["succeeded", "failed"]:
            raise LabelConflict(gettext("A terminal command cannot download labels again."))
        if batch is None:
            cancel_label(makerspace, device, command, label=label)
            error = LabelGone()
        else:
            locked_batch(label, device)
            content = build_batch_zip(batch)
            record(makerspace, device, "label_content_downloaded", label, command)
    if error is not None:
        raise error
    return content, f"qr-labels-{label.pk}.zip"
