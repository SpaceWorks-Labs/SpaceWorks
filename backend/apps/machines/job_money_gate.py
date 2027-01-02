"""Decision 2277: a prepaid job whose charge was refunded by hand neither queues nor runs.

Staff either run it free -- an explicit act with a reason, audited, by someone who may waive the
charge -- or cancel it. A price drop or a changed quote is a new price, not money given back.
"""

from django.utils.translation import gettext, gettext_noop
from rest_framework.exceptions import NotFound

from apps.audit.services import record

from .service_errors import ServiceInvalidTransition
from .service_reprint_money import money_still_held, ran_free

NOT_RUNNABLE = gettext_noop(
    "This job's payment was refunded, so it cannot queue or run. Run it free with a reason, or cancel it.")
SEND_AGAIN = gettext_noop("This job's payment was refunded. Cancel the job and ask the member to send it again.")


def refunded(job):
    """A prepaid job whose settled charge was given or offered back, and that staff did not free."""
    from .job_charges import prepaid_payment, settled

    if not job.prepay:
        return False
    payment = prepaid_payment(job)
    return settled(payment) and not money_still_held(payment) and not ran_free(job)


def held_ids(rows):
    """Accepted prepaid jobs in ``rows`` that a refund holds back: the queue goes on without them."""
    from django.db.models import Q

    from apps.payments.models import Payment

    from .job_charges import SUBJECT

    jobs = list(rows.filter(prepay=True, status="accepted").select_related("makerspace", "reprint_of"))
    if not jobs:
        return set()
    # Only a charge with a refund, a refund case or a capture flag can have been given back.
    moved = set(Payment.objects.filter(
        Q(refunds__isnull=False) | Q(refund_cases__isnull=False) | Q(capture_flags__isnull=False),
        subject_type=SUBJECT, subject_id__in=[job.reprint_of_id or job.pk for job in jobs],
    ).values_list("subject_id", flat=True))
    return {job.pk for job in jobs if (job.reprint_of_id or job.pk) in moved and refunded(job)}


def reevaluate_held_heads():
    """A refund changes no job row, so the job flow tick tells the next member they are first."""
    from django.db import transaction

    from apps.accounts import rbac
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    from . import job_policy
    from .models import MachineServiceRequest
    from .service_queue_notices import initiator_for, reevaluate_head
    from .service_workflow_helpers import _assert_request_write_allowed, _lock_scope

    rows = rbac.scope_for_scheduled_work(MachineServiceRequest.objects.filter(
        makerspace_id__in=live_space_ids(job_policy.JOB_REQUESTS)))
    held = held_ids(rows)
    for row in rows.filter(pk__in=held).select_related("queue", "bucket"):
        with (keep_going("held_queue_heads", job_id=row.pk),
              fanout_tenant_write(row.makerspace_id, operation="held_queue_heads", counts={}) as go):
            if go:
                with transaction.atomic():
                    _assert_request_write_allowed(row)  # the notice needs the space's locks: before the queue's
                    _lock_scope(row)
                    reevaluate_head(row, initiator=initiator_for(None))


def require_runnable(job):
    if refunded(job):
        raise ServiceInvalidTransition(gettext(NOT_RUNNABLE))


def run_free(job, actor, reason):
    """Staff say the refunded job runs for nothing. The authority is the one that waives its charge."""
    from apps.accounts import rbac
    from apps.payments.reconciliation_authority import _require_subject_authority
    from apps.payments.unit_payer_scope import payer_user_ids

    from .job_charges import prepaid_payment

    payment = prepaid_payment(job)
    payers = payer_user_ids(actor, job.makerspace_id, rbac.Action.RECORD_PAYMENT)
    if payers is not None and payment.member_id not in payers:
        raise NotFound(gettext("Payment not found."))
    _require_subject_authority(actor, [payment])
    record(actor, "machine_service.run_free", makerspace=job.makerspace, target=job.reprint_of or job,
           meta={"reason": reason[:500], "payment_id": payment.pk})


def require_unsettled(locked):
    """Decision 2193: one charge per job, so a paid (or waived) job's price can never change."""
    from apps.machines import job_charges
    lookup = job_charges.prepaid_payment if locked.prepay else job_charges.payment_for
    payment = lookup(locked)
    if job_charges.settled(payment):
        if not money_still_held(payment):
            raise ServiceInvalidTransition(gettext(SEND_AGAIN))
        raise ServiceInvalidTransition(gettext(
            "This job's charge is already settled, so it cannot be changed or re-priced. Cancel the job (a "
            "refund is raised for staff to decide) and ask the member to send it again."))


def release_sent_back_prepay(locked):
    """Decision 2232: a prepaid job sent back for changes needs a new quote and payment before it can be
    accepted. Only a charge still paid and untouched carries over; with charges off the job is free.
    True when the price is already settled, so no new quote may be asked for."""
    from apps.machines import job_charges, job_policy
    from apps.machines.service_workflow_review import quote_preview
    if job_policy.charges_tracked(locked.makerspace):
        payment = job_charges.payment_for(locked)
        if job_charges.settled(payment):
            if money_still_held(payment) or ran_free(locked):
                return True
            raise ServiceInvalidTransition(gettext(SEND_AGAIN))
        # A job that now prices at nothing cannot be quoted, so it must not be refused either.
        if quote_preview(locked, minutes=locked.estimated_minutes or 0).total > 0:
            raise ServiceInvalidTransition(gettext(
                "This job is paid in advance and was sent back for changes. Send a new quote; it joins the queue "
                "once the member approves it and pays."))
    locked.prepay = False
    return False
