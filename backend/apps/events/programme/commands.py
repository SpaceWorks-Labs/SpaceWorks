"""CAS and replay boundary shared by programme commands and communications."""

from django.utils.translation import gettext
import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.apps import apps
from django.db import transaction
from rest_framework.exceptions import APIException

from apps.events import event_authority
from apps.events.models import Event
from apps.events.programme_locks import fences, lock_authority
from apps.makerspaces.guards import require_module_locked
from apps.tenant_migration.gate_runtime import boundary_tenant_write

class ProgrammeConflict(APIException):
    status_code = 409
    default_code = "stale_version"

    def __init__(self, code="stale_version", detail="This item changed. Reload before saving.", *, current_version=None):
        body = {"code": code, "detail": detail, "fields": {}}
        if current_version is not None:
            body["current_version"] = current_version
        super().__init__(body)
        if current_version is not None:
            self.detail["current_version"] = current_version


class ProgrammeUnavailable(APIException):
    status_code = 503

    def __init__(self, code="programme_unavailable", detail="This event operation is unavailable."):
        super().__init__({"code": code, "detail": detail})


def fingerprint(payload):
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         cls=DjangoJSONEncoder, allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def event_version(event):
    value = getattr(event, "version", None)
    if value is None:
        raise ProgrammeUnavailable("event_version_unavailable", gettext("Event version integration is required."))
    return value


def receipt_model():
    try:
        return apps.get_model("events", "EventCommandReceipt")
    except LookupError as exc:
        raise ProgrammeUnavailable("command_receipt_unavailable", gettext("Event command receipt integration is required.")) from exc


def execute_command(*, event, actor, command, payload, expected_version, operation_id,
                    execute, permission=None, version_getter=None, authorize=None, authorize_locked=None,
                    account_ids=(), tenant_ids=(), capability_command="programme.commands.execute_command", capability_context=None):
    """Callback performs domain mutation/audit and returns a non-PII receipt.

    Receipt lookup precedes CAS but follows fresh authority checks. A retry cannot
    replay after the sender loses access, or reuse a UUID for different content.
    Domain callbacks must not perform storage/provider/network I/O under locks.
    """
    event_authority.require(actor, event, permission)
    if authorize is not None:
        authorize(event, actor)
    from apps.events.services_write_boundary import write_boundary
    def revalidate(fresh):
        from apps.events.services_preflight import fresh_actor
        live = fresh_actor(actor)
        event_authority.require(live, fresh, permission)
        if authorize is not None:
            authorize(fresh, live)

    with write_boundary(event, lock_only_tenants=(),
        pii_tenants=(event.makerspace_id, *tenant_ids), write_tenants=(event.makerspace_id,),
        actor=actor, account_ids=account_ids,
        command=capability_command, capability_context=capability_context, revalidate=revalidate):
        return _execute_fenced(event=event, actor=actor, command=command, payload=payload,
            expected_version=expected_version, operation_id=operation_id, execute=execute,
            permission=permission, version_getter=version_getter, authorize=authorize_locked or authorize)


def _execute_fenced(*, event, actor, command, payload, expected_version, operation_id,
                    execute, permission, version_getter, authorize):
    from apps.events.services_core import _locked_event
    locked = _locked_event(event.pk)
    if locked.makerspace_id != event.makerspace_id:
        raise ProgrammeConflict("scope_changed", gettext("Event ownership changed. Retry the command."))
    locked.makerspace = require_module_locked(locked.makerspace, "events")
    locked_actor = lock_authority(actor, locked)
    event_authority.require(locked_actor, locked, permission)
    if authorize is not None:
        authorize(locked, locked_actor)

    def run():
        version = version_getter(locked) if version_getter else event_version(locked)
        if expected_version != version:
            raise ProgrammeConflict(current_version=version)
        return execute(locked, locked_actor)

    return _command_receipt(locked, locked_actor, command, payload, operation_id, run)


_PREVIEW_RESPONSE_FIELDS = {
    "application_decisions.preview": {"counts", "selection"},
    "mentor_assignments.preview": {"assignments", "unsatisfied_team_ids"},
    "results.preview": {"event_id", "algorithm_version", "rounds"},
}


def preview_command(*, event, actor, command, payload, permission, authorize, calculate,
                    prepare_private=False, authorize_replay=None):
    """Retain a successful non-PII preview under the same event lock as other receipts."""
    from apps.events.services_preflight import fresh_actor
    from apps.events.services_write_boundary import write_boundary

    def revalidate(fresh):
        event_authority.require(fresh_actor(actor), fresh, permission)
        authorize(fresh)

    digest = fingerprint({"command": command, "payload": payload})
    receipts = receipt_model().objects
    operation = payload["operation_id"]
    # A key-free lookup can finish a replay even when private preparation is unavailable.
    # On a miss, repeat under the new lock before calculating or inserting.
    for prepare in (False, True) if prepare_private else (False,):
        with write_boundary(event, lock_only_tenants=(),
            pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
            actor=actor, command="programme.commands.execute_command",
            revalidate=revalidate, prepare_private=prepare) as live_actor:
            locked = Event.objects.select_related("makerspace").get(pk=event.pk)
            receipt = receipts.filter(event=locked, actor=live_actor, operation_uuid=operation).first()
            if receipt is not None:
                response = receipt.response_reference
                # Preview receipts have distinct, closed response shapes.
                if not isinstance(response, dict) or response.keys() != _PREVIEW_RESPONSE_FIELDS[command]:
                    raise _idempotency_conflict()
                if authorize_replay is not None:
                    authorize_replay(locked, response)
                if receipt.request_sha256 != digest:
                    raise _idempotency_conflict()
                return response
            if prepare or not prepare_private:
                response = calculate(locked, live_actor)
                receipts.create(event=locked, operation_uuid=operation, actor=live_actor,
                                request_sha256=digest, response_reference=response)
                return response


def _idempotency_conflict():
    return ProgrammeConflict("idempotency_conflict", gettext("This operation ID was already used."))


def _command_receipt(event, actor, command, payload, operation_id, run):
    digest = fingerprint({"command": command, "payload": payload})
    receipts = receipt_model().objects
    receipt = receipts.filter(event=event, actor=actor, operation_uuid=operation_id).first()
    if receipt is not None:
        if receipt.request_sha256 != digest:
            raise _idempotency_conflict()
        return dict(receipt.response_reference)
    response = run()
    receipts.create(
        event=event, operation_uuid=operation_id, actor=actor,
        request_sha256=digest, response_reference=response,
    )
    return response
