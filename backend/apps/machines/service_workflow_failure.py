"""What happens after a job fails (#142 OQ-8): reason code, fault, re-queue or charge.

Called by `fail()` inside its transaction, after the failed row is saved and audited:

* **space or machine fault** -- the job is re-run FREE at the front of its queue (the
  re-run keeps the original's place), at most twice automatically; after that staff
  decide (`staff_decide`). A prepaid job is covered by its original charge.
* **member or file fault** -- the member resubmits from a prefilled form, and the type's
  failure charge applies (default none; material only or full where the space set it),
  raised through L15's `create_for_failed_request`.
* **no fault given** (e.g. a device report) -- nothing automatic; staff decide.

The member sees the outcome on the job timeline.
"""

from apps.machines.service_errors import ServiceConsumptionInvalid
from apps.machines.constants import MACHINE_JOB_FAILURE_CODES
from django.utils.translation import gettext

SPACE, MEMBER = "space", "member"
STAFF_DECIDE, CLOSED = "staff_decide", "closed"


def validate_failure(code, fault):
    code, fault = str(code or "").strip(), str(fault or "").strip()
    if code and code not in MACHINE_JOB_FAILURE_CODES:
        raise ServiceConsumptionInvalid(gettext("Unknown failure reason."))
    if fault and fault not in (SPACE, MEMBER):
        raise ServiceConsumptionInvalid(gettext("Fault must be the space's or the member's."))
    return code or "other", fault


def _set_outcome(row, outcome):
    from apps.machines.models import MachineServiceRequest
    MachineServiceRequest.objects.filter(pk=row.pk).update(failure_outcome=outcome)
    row.failure_outcome = outcome


def _requeue(row_id, actor_id, root_id):
    import logging

    from django.db import transaction

    from apps.accounts.models import User
    from apps.core.lock_order import lock_makerspaces
    from apps.machines.models import MachineServiceRequest
    from apps.machines.service_workflow_actions import create_reprint
    from apps.machines.service_workflow_helpers import _audit_transition
    row = MachineServiceRequest.objects.get(pk=row_id)
    actor = User.objects.filter(pk=actor_id).first() if actor_id else None
    try:
        with transaction.atomic():
            child = create_reprint(row, actor)
            MachineServiceRequest.objects.filter(pk=child.pk, makerspace_id=row.makerspace_id).update(
                auto_requeue_count=row.auto_requeue_count + 1,
            )
            _audit_transition(actor, row, "requeued", extra={"rerun_id": child.pk, "root_id": root_id})
    except Exception:
        logging.getLogger(__name__).exception("machine_job_requeue_failed", extra={"service_request_id": row_id})
        with transaction.atomic():
            lock_makerspaces((row.makerspace_id,), role="write", serialize=True)
            _set_outcome(row, "staff_decide")
        return None
    from apps.machines.notifications_job_flow import notify_job
    notify_job(row, "requeued")
    return child


def after_fail(row, actor):
    from apps.machines import job_charges, job_policy
    if row.fail_fault == SPACE:
        root = row.reprint_of or row
        if row.auto_requeue_count < job_policy.MAX_AUTO_REQUEUES:
            # After commit, in its own transaction: `create_reprint` takes the makerspace
            # lock before the request, the order every writer uses.
            from django.db import transaction
            transaction.on_commit(lambda: _requeue(row.pk, getattr(actor, "pk", None), root.pk))
            _set_outcome(row, "requeued")
            return None
        _set_outcome(row, "staff_decide")
        return None
    if row.fail_fault == MEMBER:
        from apps.machines.job_rules import machine_type_of
        charge = job_policy.member_fault_charge(row.makerspace, machine_type_of(row))
        payment = job_charges.charge_failed(row, actor, charge)
        _set_outcome(row, "charged" if payment is not None else "free")
        if row.prepay:
            # #171 (3): the member-fault failure charge is the job's actual cost; whatever the
            # prepaid quote took above it opens a difference case for staff to approve.
            from apps.machines.job_refunds import open_difference
            open_difference(row, actor, outcome="failed", failure_charge=charge)
        return payment
    _set_outcome(row, "staff_decide")
    return None


def close_failed(service_request, actor):
    """persona-fx-machines r2 F2: staff settle a failed job that waits on their decision.

    Only a FAILED job whose outcome is `staff_decide` may close; it becomes `closed`, so the
    Queue board's "Needs a decision" column drops it. Idempotent: closing a closed job writes nothing.
    """
    from django.db import transaction
    from django.utils.translation import gettext

    from apps.machines.models import MachineServiceRequest
    from apps.machines.service_errors import ServiceInvalidTransition
    from apps.machines.service_workflow_helpers import (
        _assert_request_write_allowed, _audit_transition, _locked_request, _require_module,
    )
    with transaction.atomic():
        _assert_request_write_allowed(service_request)
        locked = _locked_request(service_request)
        _require_module(locked.makerspace)
        if locked.status != MachineServiceRequest.Status.FAILED or locked.failure_outcome not in (STAFF_DECIDE, CLOSED):
            raise ServiceInvalidTransition(gettext("Only a failed job that waits on a staff decision can be closed."))
        if locked.failure_outcome == CLOSED:
            return locked
        _set_outcome(locked, CLOSED)
        _audit_transition(actor, locked, "failed_closed", extra={"machine_id": locked.assigned_machine_id})
    return locked
