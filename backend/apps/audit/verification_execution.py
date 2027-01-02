"""One Celery attempt of an audit verification run, and its terminal mapping.

The attempt appends RUNNING in a short transaction, recomputes the work bounds and
classifies the filtered rows inside one REPEATABLE READ snapshot, then reads anchors
under the audit scope session lock with a fresh per-attempt read budget, and appends
exactly one outcome event. Retryability is decided only by the closed internal cause
``anchor_transport`` (set from ``AnchorTransportError``) or a database error -- never by
catching the compatibility ``AnchorError`` base or by a public status.
"""

import logging

from django.db import OperationalError, connection, transaction

from apps.audit.anchors import AnchorReadBudget, AnchorReadBudgetExceeded
from apps.audit.batches import scope_session_lock
from apps.audit.integrity_anchor_errors import ANCHOR_TRANSPORT
from apps.audit.integrity_rows import GenesisMembershipLimitExceeded
from apps.audit.integrity_scope import anchor_phase, local_phase
from apps.audit.models import AuditVerificationRun, AuditVerificationRunEvent

from . import verification_runs as runs
from apps.audit.constants import VERIFICATION_COUNT_FIELDS

logger = logging.getLogger(__name__)
State = AuditVerificationRunEvent.State


class RetryAttempt(Exception):
    """Ask the task to schedule the next attempt (the RETRYING event is already written)."""


def _start_attempt(run_id):
    with transaction.atomic():
        run = runs.lock_run(AuditVerificationRun.objects.filter(pk=run_id))
        latest = runs.latest_event(run) if run is not None else None
        if latest is None or latest.state not in {State.QUEUED, State.RETRYING}:
            return None, None  # duplicate delivery or already terminal
        attempt = latest.attempt + 1
        from apps.accounts import rbac
        from apps.audit.member_scope import reads_whole_space
        from apps.operations.cloud_jobs.authority import allowed
        # The event-order trigger lets QUEUED/RETRYING move only to RUNNING (or time out), so a
        # refusal is recorded as the attempt starting and then failing, never FAILED directly.
        runs.append_event(run, State.RUNNING, attempt)
        if not (allowed(run.requested_by, rbac.Action.VIEW_AUDIT, run.makerspace_id)
                and reads_whole_space(run.requested_by, run.makerspace_id)):
            runs.finish(run, State.FAILED, attempt,
                        failure_code=AuditVerificationRunEvent.FailureCode.REQUESTER_AUTHORITY_CHANGED)
            return None, None
    return run, attempt


def _snapshot(run):
    filters = runs.run_filters(run)
    # Only an outermost transaction can choose its isolation level; under a test's
    # wrapping transaction this is a savepoint and inherits the outer snapshot.
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        rows_qs = runs.run_rows(run.makerspace_id, filters, run.snapshot_max_id)
        try:
            runs.check_bounds(runs.work_bounds(run.makerspace_id, rows_qs))
        except runs.VerificationRefused:
            return None  # grew after admission: load nothing, call no sink
        rows = list(rows_qs.order_by("pk"))
        return local_phase(run.makerspace_id, rows)


def _fields(result):
    return {
        **{name: result.counts.get(name, 0) for name in VERIFICATION_COUNT_FIELDS},
        "chain_status": result.chain_status,
        "anchor_status": result.anchor_status,
        "first_audit_log_id": result.first_audit_log_id,
        "first_batch_seq": result.first_batch_seq,
    }


def _terminal(result):
    if result.anchor_status == "unavailable" or result.chain_status == "unavailable":
        return State.INCOMPLETE, "verification_unavailable"
    if result.counts.get("mac_unavailable_count") or result.counts.get("batch_unavailable_count"):
        return State.INCOMPLETE, "verification_unavailable"
    return State.SUCCEEDED, ""


def execute_attempt(run_id):
    run, attempt = _start_attempt(run_id)
    if run is None:
        return None
    try:
        with scope_session_lock(run.makerspace_id) as guard:
            guard.assert_valid()
            result = _snapshot(run)
            if result is None:
                return runs.finish(run, State.INCOMPLETE, attempt,
                                   failure_code="verification_bounds_exceeded")
            try:
                guard.assert_valid()
                anchor_phase(run.makerspace_id, result,
                             read_budget=AnchorReadBudget(runs.MAX_ANCHOR_READS),
                             genesis_row_limit=runs.MAX_EXPANDED_LEAVES)
                guard.assert_valid()
            except (AnchorReadBudgetExceeded, GenesisMembershipLimitExceeded):
                result.anchor_status = "unavailable"
                return runs.finish(run, State.INCOMPLETE, attempt,
                                   failure_code="verification_bounds_exceeded", **_fields(result))
    except OperationalError:
        logger.warning("audit_verification_database_error", extra={"run_id": run_id})
        if attempt < runs.MAX_ATTEMPTS:
            return _retry(run, attempt)
        return runs.finish(run, State.FAILED, attempt, failure_code="database_retry_exhausted")
    if result.cause == ANCHOR_TRANSPORT:
        if attempt < runs.MAX_ATTEMPTS:
            return _retry(run, attempt, **_fields(result))
        return runs.finish(run, State.INCOMPLETE, attempt,
                           failure_code="anchor_retry_exhausted", **_fields(result))
    state, code = _terminal(result)
    return runs.finish(run, state, attempt, failure_code=code, **_fields(result))


def _retry(run, attempt, **fields):
    event = runs.finish(run, State.RETRYING, attempt, **fields)
    if event is not None and event.state == State.RETRYING and event.attempt == attempt:
        raise RetryAttempt() from None
    return event


def fail_attempt(run_id, failure_code):
    """Close a RUNNING attempt after a soft time limit or an unexpected error."""
    with transaction.atomic():
        run = runs.lock_run(AuditVerificationRun.objects.filter(pk=run_id))
        if run is None:
            return None
        latest = runs.latest_event(run)
        if latest is None or latest.state not in AuditVerificationRunEvent.ACTIVE_STATES:
            return latest
        state = State.TIMED_OUT if failure_code == "soft_time_limit" else State.FAILED
        if latest.state in {State.QUEUED, State.RETRYING}:
            state = State.TIMED_OUT  # neither waiting state may fail an unstarted attempt
        return runs.finish(run, state, latest.attempt, failure_code=failure_code)
