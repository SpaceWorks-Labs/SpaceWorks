"""Commands the server sends an adapter (control, indicate, aim, snapshot, unlock): enqueue, lease, ack.

Staff enqueue through ``enqueue`` (RBAC, machine scope, schema-validated params, audit with the staff actor).
The adapter leases one command at a time (at-least-once, lease expiry returns it to the queue, bounded
attempts) and acknowledges it with an outcome. A command outlives neither its TTL nor its device key: an
expired command is never leased again, a lease never runs past the command's TTL, and an ack that arrives after
the lease lapsed, after the TTL or under a rotated key is refused (and recorded) instead of completing it.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.devices import protocol
from apps.devices.adapter_access import adapter_device, adapters_enabled, authorize_staff, locked_report_binding, require_adapters, scoped_binding, switch_for
from apps.devices.adapters.registry import command_schema
from apps.devices.adapters.schema import CODE, obj, text
from apps.devices.models import AdapterBinding, AdapterCommand, Device
from apps.devices.report_replay import intent_sha256, target_audits
from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused, SubmissionKey
from apps.devices.services_adapter_core import AdapterError, audit_adapter, check, superseded
from apps.devices.services_locks import lock_tenant
from apps.devices.stop_commands import SUPERSEDED, is_cancelled_by, is_stop
from apps.devices.stop_marks import NOT_SENT, is_start, refuse_stale_start
from apps.devices.tagout_hold import TAGGED_OUT, held_out
from apps.space_controls.machine_stops import only_stops, refuse_a_start

COMMAND_TTL_SECONDS = 600
ACK = obj({"lease_token": text(128, minLength=32), "outcome": {"type": "string", "enum": ["succeeded", "failed"]},
           "result_code": CODE}, ["lease_token", "outcome"])
Status = AdapterCommand.Status


def enqueue(actor, binding_id, capability, command, params, *, idempotency_key=None, operation="adapter.command",
            after_stop=NOT_SENT):
    # Resolved through the actor's MANAGE_DEVICES scope, so another tenant's binding UUID is the same 404 as a
    # missing one, never a 403 that confirms it exists (L-A6). Machine scope and the switch are checked inside.
    binding = scoped_binding(actor, binding_id, child=switch_for(capability))
    schema = command_schema(capability, command)
    if schema is None:
        raise AdapterError("command_unknown", "No such command for this capability.")
    check(schema, params, label="command params")
    submission = SubmissionKey.parse(idempotency_key, actor=actor, operation=operation,
                                     payload={"capability": capability, "command": command, "params": params})
    with transaction.atomic():
        makerspace = lock_tenant(binding.makerspace_id)
        refuse_a_start(makerspace.pk, capability, command, params)
        device = Device.objects.select_for_update().get(pk=binding.device_id)
        from django.shortcuts import get_object_or_404
        binding = get_object_or_404(AdapterBinding.objects.select_for_update(), pk=binding.pk, makerspace=makerspace,
                                   device=device)
        authorize_staff(actor, makerspace.pk, binding.machine, child=switch_for(capability))
        if capability not in binding.capabilities or not binding.enabled:
            raise AdapterError("capability_missing", "This binding does not serve that capability.", status_code=409)
        if device.status != Device.Status.ACTIVE:
            raise AdapterError("adapter_unavailable", "The adapter is not active.", status_code=409)
        if submission is not None:
            prior = AdapterCommand.objects.filter(makerspace=makerspace, binding=binding, created_by=actor,
                                                   submission_key=submission.key).order_by(
                                                       "-created_at", "-id").first()
            if prior is not None:
                if (prior.capability, prior.command, prior.params) != (capability, command, params):
                    raise IdempotencyKeyReused()
                # A stop that has ended is no answer to somebody who presses stop again: that press is a new command.
                if not is_stop(capability, command, params) or prior.status in (Status.QUEUED, Status.LEASED):
                    return prior
        if is_start(capability, command, params):  # after the replay: a retry of an accepted start starts nothing
            refuse_stale_start(actor, makerspace.pk, after_stop, machine_id=binding.machine_id, binding_id=binding.pk)
        if command == "snapshot":
            # Generic command enqueue is also a snapshot creator, independent of
            # the camera convenience endpoint. Both share the tenant fence.
            from apps.managed_hosting.extra_quotas import check_extra_quota
            check_extra_quota(makerspace, "adapter_snapshots")
        now = timezone.now()
        row = AdapterCommand.objects.create(
            makerspace=makerspace, device=device, binding=binding, device_key_version=device.key_version,
            capability=capability, command=command, params=params, created_by=actor,
            submission_key=submission.key if submission else "",
            expires_at=now + timedelta(seconds=COMMAND_TTL_SECONDS))
        supersede_starts(row, now)
        # Params are never echoed (a pose is staff-only data); the command name and ids are the trail.
        audit.record(actor, "devices.adapter_command_queued", makerspace=makerspace, target=device, meta={
            "device_id": str(device.pk), "binding_id": str(binding.pk), "capability": capability,
            "command": command, "command_id": str(row.pk)})
        from apps.devices.services_adapter_webhook import wake
        transaction.on_commit(lambda: wake(
            device, "command.queued", binding_id=binding.pk, capability=capability, command=command,
        ), robust=True)
    return row


def supersede_starts(stop, now):
    """Close the earlier starts a new stop cancels, waiting or already handed to an adapter: commands and jobs.

    Every place that queues a command calls this in the same transaction, under the tenant lock. A machine may have
    more than one adapter (a plug and a printer), so its starts are looked for by machine. A closed command is never
    leased again, and a late ack cannot reopen it.
    """
    if not is_stop(stop.capability, stop.command, stop.params):
        return
    machine_id = stop.binding.machine_id
    target = {"binding": stop.binding} if machine_id is None else {"binding__machine_id": machine_id}
    earlier = AdapterCommand.objects.select_for_update(of=("self",)).filter(
        status__in=(Status.QUEUED, Status.LEASED), **target).exclude(pk=stop.pk)
    for start in earlier:
        if is_cancelled_by(stop, start):
            _fail_delivery(start.device, start, SUPERSEDED, now)
    from apps.devices.stop_jobs import cancel_waiting_jobs
    cancel_waiting_jobs(stop)


def _release_expired(device, now):
    """Expire every command past its TTL (queued OR leased) first, then requeue only lapsed leases still in TTL.

    The order matters: requeueing first would hand a door ``unlock`` the adapter sat on past its TTL straight
    back out as a fresh lease.
    """
    expired = AdapterCommand.objects.select_for_update().filter(
        device=device, status__in=(Status.QUEUED, Status.LEASED), expires_at__lte=now)
    for command_id, binding_id in expired.values_list("pk", "binding_id"):
        expired.filter(pk=command_id).update(status=Status.EXPIRED, result_code="expired", completed_at=now,
                                             lease_token_digest=None, lease_expires_at=None)
        audit_adapter(device.makerspace, device, "devices.adapter_command_expired", meta={
            "binding_id": str(binding_id), "command_id": str(command_id), "reason": "expired"})
    AdapterCommand.objects.filter(device=device, status=Status.LEASED, lease_expires_at__lte=now,
                                  expires_at__gt=now).update(
        status=Status.QUEUED, lease_token_digest=None, lease_expires_at=None)


def _next_queued(device, now, *, stops_only=False):
    """The oldest waiting stop of any target, else the oldest command: a stop never waits behind other machines' work."""
    waiting = AdapterCommand.objects.select_for_update(skip_locked=True, of=("self",)).select_related("binding").filter(
        device=device, status=Status.QUEUED, device_key_version=device.key_version, binding__enabled=True,
        expires_at__gt=now,
    ).order_by("created_at", "id")
    stop = next((row for row in waiting if is_stop(row.capability, row.command, row.params)), None)
    return stop if stop is not None or stops_only else waiting.first()


def _undeliverable(device, command):
    """Why a queued command must not reach the adapter, or "" to deliver it.

    A command whose capability's child switch went off after it was queued (a door ``unlock`` once
    ``machines.integrations.access`` is off, a ``snapshot`` once ``.video`` is off) fails closed instead of running.
    """
    if command.attempts >= settings.DEVICE_COMMAND_MAX_ATTEMPTS:
        return "attempts_exhausted"
    if is_start(command.capability, command.command, command.params) and held_out(command.binding.machine_id):
        return TAGGED_OUT  # second line: the tag-out itself already closes what was waiting
    switch = switch_for(command.capability)
    if switch and not adapters_enabled(device.makerspace_id, switch):
        return "capability_switched_off"
    try:
        locked_report_binding(device, command.capability, binding_id=command.binding_id)
    except NotFound:
        return "binding_unavailable"
    return ""


def lease(principal):
    now = timezone.now()
    with transaction.atomic():
        device = adapter_device(principal, lock=True)
        _release_expired(device, now)
        # A space that is closed for writes hands out stops and nothing else; the rest waits or expires.
        stops_only = only_stops(device.makerspace_id)
        command = _next_queued(device, now, stops_only=stops_only)
        while command is not None and (refusal := _undeliverable(device, command)):
            _fail_delivery(device, command, refusal, now)
            command = _next_queued(device, now, stops_only=stops_only)
        if command is None:
            return {"command": None}
        token = secrets.token_urlsafe(32)
        command.status, command.attempts = Status.LEASED, command.attempts + 1
        command.lease_token_digest = protocol.sha256_hex(token.encode("ascii"))
        # A lease never outlives the command: the adapter may not act on it after its TTL.
        command.lease_expires_at = min(now + timedelta(seconds=settings.DEVICE_COMMAND_LEASE_SECONDS),
                                       command.expires_at)
        command.save(update_fields=["status", "attempts", "lease_token_digest", "lease_expires_at"])
        # The queue row names who asked (``queued``); this row is the delivery half of the trail. Neither the lease
        # token nor the params (a pose is staff-only data) are recorded.
        audit_adapter(device.makerspace, device, "devices.adapter_command_leased", meta={
            "binding_id": str(command.binding_id), "command_id": str(command.pk),
            "capability": command.capability, "command": command.command, "attempt": command.attempts})
    return {"command": {
        "command_id": str(command.pk), "binding_id": str(command.binding_id), "capability": command.capability,
        "command": command.command, "params": command.params, "lease_token": token,
        "lease_expires_at": int(command.lease_expires_at.timestamp())}}


def _late(command, now):
    """Why an ack holding the right token is still refused, or "": command expired or lease lapsed."""
    if command.expires_at <= now:
        return "command_expired"
    if command.lease_expires_at is None or command.lease_expires_at <= now:
        return "lease_lapsed"
    return ""


def _refuse_late(device, command, reason, outcome, now):
    """Close an expired command or requeue a lapsed lease within TTL, with a trail."""
    command.lease_token_digest, command.lease_expires_at = None, None
    if reason == "lease_lapsed":
        command.status = Status.QUEUED
    else:
        command.status, command.result_code, command.completed_at = Status.EXPIRED, reason, now
    command.save(update_fields=["status", "result_code", "completed_at", "lease_token_digest", "lease_expires_at"])
    audit_adapter(device.makerspace, device, "devices.adapter_command_ack_refused", meta={
        "binding_id": str(command.binding_id), "command_id": str(command.pk), "reason": reason,
        "reported_outcome": outcome})


def _fail_delivery(device, command, reason, now):
    command.status, command.result_code, command.completed_at = Status.FAILED, reason, now
    command.lease_token_digest, command.lease_expires_at = None, None
    command.save(update_fields=["status", "result_code", "completed_at", "lease_token_digest", "lease_expires_at"])
    audit_adapter(device.makerspace, device, "devices.adapter_command_delivery_failed", meta={
        "binding_id": str(command.binding_id), "command_id": str(command.pk), "reason": reason})


def _ack_receipt(device, command):
    return target_audits(device).filter(
        actor__isnull=True, action="devices.adapter_command_acked", meta__command_id=str(command.pk),
        meta__binding_id=str(command.binding_id), meta__outcome=command.status,
    ).values_list("meta", flat=True).first()


def _replay_ack(device, command, receipt, body):
    if "key_version" in receipt:
        if receipt["key_version"] != device.key_version:
            raise NotFound()
        _match_lease(body, receipt.get("lease_digest"))
        matches = _ack_intent(body) == receipt["intent_sha256"]
    else:
        # HEAD cleared the lease hash. The command still pins the credential,
        # and its device-authored ack proves how it reached the terminal state.
        check(ACK, body, label="command ack")
        matches = (body["outcome"], body.get("result_code", "")) == (command.status, command.result_code)
    if not matches:
        raise AdapterError("operation_conflict", gettext("This operation ID was already used."), status_code=409)
    return {"command_id": str(command.pk), "status": command.status}


def _ack_intent(body):
    return intent_sha256({key: value for key, value in body.items() if key != "lease_token"})


def _match_lease(body, expected):
    token = body.get("lease_token") if isinstance(body, dict) else None
    if not isinstance(token, str) or not expected or not secrets.compare_digest(
            expected, protocol.sha256_hex(token.encode("utf-8"))):
        raise AdapterError("lease_mismatch", "That lease token does not own this command.", status_code=409)


def acknowledge(principal, command_id, body):
    check(ACK, body, label="command ack")
    now = timezone.now()
    late = ""
    with transaction.atomic():
        device = adapter_device(principal, lock=True)
        command = AdapterCommand.objects.select_for_update().filter(
            pk=command_id, makerspace_id=device.makerspace_id, device=device, device_key_version=device.key_version,
        ).first()
        if command is None:
            raise NotFound()
        binding = locked_report_binding(device, command.capability, binding_id=command.binding_id, check_feature=False)
        if command.created_at < binding.created_at:
            raise NotFound()
        if command.status in (Status.SUCCEEDED, Status.FAILED):
            receipt = _ack_receipt(device, command)
            if receipt is None:
                raise superseded() if command.result_code in (SUPERSEDED, TAGGED_OUT) else NotFound()
            return _replay_ack(device, command, receipt, body)
        _match_lease(body, command.lease_token_digest)
        if command.status != Status.LEASED:
            raise AdapterError("lease_expired", "The lease is no longer active.", status_code=410)
        late = _late(command, now)
        if late:
            # Persisted before the error is raised (outside this block), so the refusal and its trail commit.
            _refuse_late(device, command, late, body["outcome"], now)
        else:
            command.status = Status.SUCCEEDED if body["outcome"] == "succeeded" else Status.FAILED
            command.result_code = body.get("result_code", "")
            lease_digest = command.lease_token_digest
            command.completed_at, command.lease_token_digest = now, None
            command.save(update_fields=["status", "result_code", "completed_at", "lease_token_digest"])
            audit_adapter(device.makerspace, device, "devices.adapter_command_acked", meta={
                "binding_id": str(command.binding_id), "command_id": str(command.pk),
                "capability": command.capability, "command": command.command, "outcome": command.status,
                "key_version": device.key_version, "lease_digest": lease_digest, "intent_sha256": _ack_intent(body)})
    if late:
        raise AdapterError("lease_expired", "The lease is no longer active.", status_code=410)
    return {"command_id": str(command.pk), "status": command.status}
