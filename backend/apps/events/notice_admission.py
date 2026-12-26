"""Re-admit an events notice that is emitted after its command committed (decision 583).

A write boundary clears its admission before Django runs ``on_commit`` hooks, so a
hook that creates a notification envelope (a mapped, tenant-encrypted row) would
otherwise fail closed with ``EventsAdmissionRequired``. The hook is not a new
decision: it runs under a fresh read admission for the same event, and a notice
whose event or module is gone by then is simply not sent.
"""
import logging
from contextlib import contextmanager
from functools import wraps

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import APIException, NotFound

from apps.core.lock_order import lock_makerspaces
from apps.encryption.events_admission import EventsAdmissionRequired
from apps.integrations.fanout_attempt import destination_outcomes
from apps.integrations.notification_cloud_fanout import UnsupportedFanout
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import assert_write_allowed
from apps.tenant_migration.models_source_gate import SourceMigrationGate

logger = logging.getLogger(__name__)


def home_space_binding(event, space):
    """Bind the host and the space a member registered through: their membership and notices are there."""
    from apps.tenant_rls.context import tenant_context
    return tenant_context({event.makerspace_id, space.pk}, label="events.home_space")


def run_admitted(event, function):
    """Run ``function`` under a live system admission for ``event``; refuse quietly if it is gone.

    Call it only from an ``on_commit`` hook or a sweep, never inside an outer admission: it clears the grant on exit.
    """
    from apps.encryption.events_admission import clear_grant, strict_active
    if not strict_active():
        return function()
    from .services_write_boundary import read_boundary
    admitted = []
    try:
        with read_boundary(event, actor=None, command="notice_admission.run_admitted",
                           revalidate=lambda fresh: None):
            admitted.append(True)
            try:
                return function()
            finally:
                clear_grant()  # the short admission ends with the call, it never lingers for the scope
    except (APIException, Http404, ObjectDoesNotExist) as exc:
        if admitted:
            raise
        logger.info("events_notice_skipped", extra={"event_id": getattr(event, "pk", None),
                                                    "reason": type(exc).__name__})
        return None


def cover_commit_hooks(stack, event):
    """Every hook registered from here until ``stack`` closes re-admits for ``event``, unless an inner command
    already covered it: in a command over several events (a bulk decision) each hook keeps its own event."""
    connection = transaction.get_connection()
    first = len(connection.run_on_commit)

    def cover():
        connection.run_on_commit[first:] = [
            (savepoints, hook if getattr(hook, "_events_covered", False) else _readmitted(event, hook), robust)
            for savepoints, hook, robust in connection.run_on_commit[first:]]

    stack.callback(cover)


def end_admission(stack, event):
    """A write boundary's grant ends before the commit, so every hook the command registers re-admits.

    Call it where the command starts. This covers each ``on_commit`` under the boundary (charges, refund
    cases, passes, notices, signals in other apps): none of them has to remember to do it.
    """
    from apps.encryption.events_admission import clear_grant

    cover_commit_hooks(stack, event)
    stack.callback(clear_grant)


def _readmitted(event, hook):
    @wraps(hook)
    def run():
        from apps.encryption.events_admission import effective_grant, strict_active

        if not strict_active() or effective_grant() is not None:
            return hook()
        ran = []

        def admitted():
            ran.append(True)
            return hook()

        result = run_admitted(event, admitted)
        # Refused (the event or the module is gone): the hook still runs and meets its own refusals.
        return result if ran else hook()

    run._events_covered = True
    return run


def gate_refusal(exc):
    if exc.source_state == SourceMigrationGate.State.MIGRATED_OUT:
        return {"state": "retired", "reason": exc.source_state}
    return {"state": "retry", "reason": exc.code}


def admit_locked_destinations(locked, pending, refused):
    refused.update({str(pk): {"state": "retired", "reason": "destination_missing"} for pk in pending - locked})
    admitted = set()
    for tenant_id in sorted(locked):
        try:
            assert_write_allowed(tenant_id)
            lock_makerspaces((tenant_id,), role="write", pii_tenants=())
        except SourceMigrationGateClosed as exc:
            refused[str(tenant_id)] = gate_refusal(exc)
        except NotFound:
            refused[str(tenant_id)] = {"state": "retired", "reason": "destination_unservable"}
        else:
            admitted.add(tenant_id)
    return admitted


@contextmanager
def organizer_notice(event_id, destination_id):
    try:
        with transaction.atomic():
            yield
    except (BudgetExpired, GuardLost, UnsupportedFanout, EventsAdmissionRequired):
        raise
    except Exception:
        if destination_outcomes() is not None:
            raise
        logger.warning("event_organizer_notice_failed", extra={
            "event_id": event_id, "makerspace_id": destination_id,
        }, exc_info=True)
