"""session.start / session.stop / usage.log: an adapter drives the machine-session workflow, never a second one.

``start`` makes the same access decision as ``access.authorize`` and then calls ``machines.sessions_service.start``
(source ``device``), so machine access, check-in, booking, lockout, the frozen rate and the monthly session limit are
the ones members and staff already obey. ``stop`` closes only a session THIS adapter started, through
``sessions_service.stop`` (usage entry and charge are raised there, in the charge-tracking ledger). The minutes an
adapter reports are bounded by the session's real elapsed time and its cap (decision 336h): a report that disagrees
with the wall clock bills the bounded wall-clock time and holds the session for staff review. ``usage.log`` is
immutable evidence of what the machine measured; it never edits a session or a charge.
"""
import math
from datetime import datetime, timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.devices.adapter_access import (
    ACCESS_SWITCH, USAGE_SWITCH, adapter_device, admit_addressed_binding, admit_keyed_report_binding, locked_report_binding, require_adapters,
)
from apps.devices.adapters.caps.session import START, STOP
from apps.devices.adapters.caps.usage_log import LOG
from apps.devices.models import AdapterBinding, AdapterUsageLog
from apps.devices.report_replay import (
    binding_generation, intent_sha256, receipt_key_matches, resolve_report_replay, scoped_receipt, target_audits, validation_before_lookup,
)
from apps.devices.services_adapter_access import decide, log_decision, max_seconds, normalise_reason
from apps.devices.services_adapter_core import AdapterError, audit_adapter, check, check_storable
from apps.machines.sessions_state import FEATURE as SESSIONS_SWITCH

REF = "adapter:{}"
TOLERANCE_MINUTES = 1  # rounding and clock skew between the adapter's count and the server clock
STOP_ACK = "devices.adapter_session_stopped"
USAGE_ACK = "devices.adapter_usage_logged"


def start(principal, body):
    check(START, body, label="session start")
    require_adapters(principal.makerspace_id, SESSIONS_SWITCH)
    from apps.machines import event_use
    from apps.machines.models import MachineSession
    from apps.machines.sessions_rules import SessionRefused
    from apps.machines.sessions_service import start as start_session
    now = timezone.now()
    with transaction.atomic():
        device = adapter_device(principal, lock=True, mapped_write=True, child=ACCESS_SWITCH)
        require_adapters(device.makerspace_id, SESSIONS_SWITCH)
        binding = admit_addressed_binding(device, "session.start", body, START, label="session start")
        if binding.target_type != "machine" or binding.machine_id is None:
            raise AdapterError("unsupported_target", "Sessions run on a machine binding.", status_code=409)
        member, machine, reason = decide(device, binding, body["credential"], now)
        session = None
        if reason == "ok":
            try:
                with transaction.atomic():
                    session = start_session(machine, member, actor=None, source=MachineSession.Source.DEVICE, now=now)
                    MachineSession.objects.filter(pk=session.pk).update(
                        device_job_ref=binding_generation(binding, device.key_version))
                    event_use.attach_quiet(session, body.get("event_id"))
            except SessionRefused as exc:
                reason = normalise_reason(getattr(exc, "code", "machine_unavailable"))
        log_decision(device, binding, body["credential"]["type"], member, reason, now,
                     session_id=session.pk if session else None)
    if session is None:
        return {"allowed": False, "decision": "denied", "reason": reason}
    return {"allowed": True, "decision": "allowed", "reason": "ok", "session_id": session.pk,
            "max_seconds": max_seconds(machine, binding)}


def checked_minutes(device, session, reported, now, *, binding=None):
    """``(minutes to bill, flag for review)`` for adapter-reported minutes (``None`` = the wall clock, unflagged).

    Billable time never exceeds the session's elapsed wall-clock minutes or its cap (machine policy, shortened by the
    adapter config) plus the tolerance. Over-reporting beyond that, or reporting well under the wall clock (more than
    10% and the tolerance), bills ``min(elapsed, cap)`` and flags the session, so staff confirm or amend it before any
    charge is final: a compromised or buggy adapter can neither overcharge a member nor give use away.
    """
    if reported is None:
        return None, False
    elapsed = max(round((now - session.started_at).total_seconds() / 60), 0)
    if binding is None:
        binding = AdapterBinding.objects.filter(device=device, makerspace_id=device.makerspace_id, target_type="machine",
                                                machine_id=session.machine_id, enabled=True).first()
    cap = math.ceil(max_seconds(session.machine, binding) / 60)
    bounded = min(elapsed, cap)
    ceiling = bounded + TOLERANCE_MINUTES
    floor = elapsed - max(2 * TOLERANCE_MINUTES, math.ceil(elapsed * 0.1))
    if floor <= reported <= ceiling:
        return reported, False
    return bounded, True


def stop(principal, session_id, body):
    from apps.machines.models import MachineSession
    from apps.machines.sessions_rules import SessionRefused
    from apps.machines.sessions_service import stop as stop_session
    from apps.machines.sessions_state import FEATURE, require_sessions
    check_storable(STOP, body, label="session stop")
    with transaction.atomic(), validation_before_lookup(lambda: check(STOP, body, label="session stop")) as require_valid:
        device = adapter_device(principal, lock=True, mapped_write=True, child=FEATURE)
        require_sessions(device.makerspace)
        sessions = MachineSession.objects.filter(
            pk=session_id, makerspace_id=device.makerspace_id, source=MachineSession.Source.DEVICE,
            machine__makerspace_id=device.makerspace_id)
        machine_id = sessions.values_list("machine_id", flat=True).first()
        if machine_id is None:
            raise NotFound()
        binding = locked_report_binding(device, "session.stop", machine_id=machine_id)
        session = sessions.select_for_update(of=("self",)).filter(machine_id=machine_id).first()
        if session is None or not _owns_session(device, binding, session):
            raise NotFound()
        receipts = _report_receipts(session, STOP_ACK)

        def current(_rechecking):
            if session.ended_at is None:
                return None
            return receipts.filter(meta__key_version=device.key_version).filter(
                Q(meta__binding_id=str(binding.pk)) | ~Q(meta__has_key="binding_id")
            ).first()

        def replay(receipt):
            if receipt["intent_sha256"] != intent_sha256(body):
                raise _operation_conflict()
            return {"session_id": session.pk, "stopped": True, "minutes": receipt["minutes"]}

        def validate():
            require_valid()
            if session.ended_at is not None:
                raise _session_closed()
            reason = MachineSession.StopReason.MEMBER if body.get("reason") == "member" else MachineSession.StopReason.DEVICE
            reported = body.get("active_minutes", 0) + body.get("idle_minutes", 0) if "active_minutes" in body else None
            now = timezone.now()
            minutes, flag = checked_minutes(device, session, reported, now, binding=binding)
            return reason, reported, now, minutes, flag

        repeated, reply = resolve_report_replay(current=current, replay=replay, validate=validate, reserved=lambda: False)
        if repeated:
            return reply
        reason, reported, now, minutes, flag = reply
        try:
            session = stop_session(session, actor=None, reason=reason, at=now, minutes=minutes, flag=flag)
        except SessionRefused as exc:
            raise _session_closed(getattr(exc, "code", "session_closed")) from exc
        meta = {"session_id": session.pk, "reason": reason, "minutes": session.duration_minutes,
                "intent_sha256": intent_sha256(body), "key_version": device.key_version, "binding_id": str(binding.pk)}
        if flag:
            meta.update(minutes_flagged=True, reported_minutes=reported, billed_minutes=minutes)
        audit_adapter(device.makerspace, device, STOP_ACK, target=session, meta=meta)
    return {"session_id": session.pk, "stopped": True, "minutes": session.duration_minutes}


def _owns_session(device, binding, session):
    if session.device_job_ref == binding_generation(binding, device.key_version):
        return True
    # Legacy starts stored only the adapter ID. Use server creation time, since
    # started_at expresses the measured session time rather than row provenance.
    return (session.device_job_ref == REF.format(device.pk) and session.created_at >= binding.created_at
            and receipt_key_matches(device, recorded_at=session.created_at))


def _session_closed(code="session_closed"):
    return AdapterError(code, gettext("This session has already stopped."), status_code=409)


def log_usage(principal, body):
    check_storable(LOG, body, label="usage log")
    with transaction.atomic(), validation_before_lookup(lambda: check(LOG, body, label="usage log")) as require_valid:
        device = adapter_device(principal, lock=True, child=USAGE_SWITCH)
        binding = admit_keyed_report_binding(device, "usage.log", body, LOG, label="usage log", machine_only=True)
        claims = AdapterUsageLog.objects.filter(makerspace_id=device.makerspace_id, device=device,
                                                operation_id=body["operation_id"])

        def current(rechecking):
            prior = scoped_receipt(claims.filter(binding=binding, created_at__gte=binding.created_at), rechecking)
            if prior is None:
                return None
            receipt = _report_receipts(prior, USAGE_ACK).first()
            version = receipt.get("key_version") if receipt is not None else None
            return (prior, receipt) if receipt_key_matches(device, version, recorded_at=prior.created_at) else None

        def validate():
            require_valid()
            values, intent = _usage_intent(binding, body)
            if values["ended_at"] < values["started_at"]:
                raise AdapterError("invalid_range", gettext("ended_at is before started_at."))
            return values, intent

        def resolve(*, recovering=False):
            if recovering:
                check_storable(LOG, body, label="usage log")
            return resolve_report_replay(
                current=current, replay=lambda prior: _replay_usage(*prior, binding, body),
                validate=validate, reserved=claims.exists, recovering=recovering, recheck_on=(AdapterError,))

        repeated, result = resolve()
        if repeated:
            return result
        values, intent = result
        try:
            with transaction.atomic():
                row = claims.create(makerspace_id=device.makerspace_id, device=device,
                                    operation_id=body["operation_id"], **values)
        except IntegrityError as exc:
            if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "adapter_usage_once":
                raise
            return resolve(recovering=True)[1]
        audit_adapter(device.makerspace, device, USAGE_ACK, target=row, meta={
            "binding_id": str(binding.pk), "usage_id": str(row.pk), "outcome": body["outcome"],
            "intent_sha256": intent, "key_version": device.key_version, "operation_id": body["operation_id"]})
        return {"operation_id": body["operation_id"], "result": "stored"}


def _usage_intent(binding, body):
    values = dict(binding_id=binding.pk, session_id_snapshot=body.get("session_id"),
                  started_at=datetime.fromtimestamp(body["started_at"], tz=dt_timezone.utc),
                  ended_at=datetime.fromtimestamp(body["ended_at"], tz=dt_timezone.utc),
                  active_minutes=body["active_minutes"], idle_minutes=body["idle_minutes"],
                  outcome=body["outcome"], error_code=body.get("error_code", ""), consumptions=body.get("consumptions", []))
    return values, intent_sha256({**values, "stop_reason": body.get("stop_reason")})


def _replay_usage(prior, receipt, binding, body):
    try:
        check(LOG, body, label="usage log")
        values, intent = _usage_intent(binding, body)
    except (AdapterError, OverflowError, OSError, ValueError) as exc:
        raise _operation_conflict() from exc
    if receipt is not None:
        if receipt["intent_sha256"] != intent:
            raise _operation_conflict()
    # HEAD stored the usage interval and outcome, but had no column for stop_reason.
    elif intent_sha256({name: getattr(prior, name) for name in values}) != intent_sha256(values):
        raise _operation_conflict()
    return {"operation_id": body["operation_id"], "result": "duplicate"}


def _report_receipts(target, action):
    return target_audits(target).filter(action=action, actor__isnull=True).order_by("pk").values_list("meta", flat=True)


def _operation_conflict():
    return AdapterError("operation_conflict", gettext("This operation ID was already used."), status_code=409)
