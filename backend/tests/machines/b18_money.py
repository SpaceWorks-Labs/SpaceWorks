"""backend-B18: build a machine job at a step, with its one charge in a given state."""
from django.db import transaction

from apps.machines import role_scope, service_workflow_review as review
from apps.machines.models import MachineServiceRequest, MakerspaceMachineTypePolicy
from apps.machines.service_workflow import fail, start
from apps.payments.models import Payment, RefundCase
from apps.payments.reconciliation import mark_offline, waive
from tests.machines.d15_jobs_helpers import priced
from tests.machines.eta_helpers import job, owner, world
from tests.return_helpers import settlement_details

S = MachineServiceRequest.Status
SUBJECT = "machine_service_request"
STATES = ("none", "unpaid", "paying", "paid", "offered", "refunded", "waived")


def charges(row):
    return Payment.objects.filter(subject_type=SUBJECT, subject_id=(row.reprint_of or row).pk)


def _before(payment, w, state):
    """The part of a charge state that exists before the job can move on."""
    if state in ("paid", "offered", "refunded"):
        mark_offline(payment, w.staff, settlement=settlement_details())
    elif state == "waived":
        waive(payment, w.staff)
    elif state == "paying":
        Payment.objects.filter(pk=payment.pk).update(provider="stripe", stripe_checkout_session_id=f"cs_{payment.pk}")


def _after(payment, w, state):
    """Money offered or given back once the job stands where the step needs it."""
    from django.utils import timezone
    from apps.payments.services_refund_cases import open_due_case
    from apps.payments.services_refunds_offline import record_offline_refund
    payment = Payment.objects.get(pk=payment.pk) if payment else None
    if state == "offered":
        with transaction.atomic():
            opened = open_due_case(payment, reason_code=RefundCase.ReasonCode.STAFF_CANCELLED, actor=w.staff)
        # A member-fault failure already offers the run's difference back, so there may be nothing more to open.
        assert opened or RefundCase.objects.filter(payment=payment, status__in=RefundCase.ACTIVE_STATUSES).exists()
    elif state == "refunded":
        record_offline_refund(payment, amount=str(payment.amount), reason="Returned", actor=w.staff,
                              receipt={"method": "cash", "reference": "slip", "refunded_at": timezone.now()})


def build(slug, state, stage):
    """`stage`: approved | accepted | running | failed_space | failed_member | failed_unknown.

    "none" is the job nothing was raised for: pay at completion, so no charge exists yet.
    """
    w = priced(world(slug))
    if state != "none":
        MakerspaceMachineTypePolicy.objects.create(makerspace=w.space, machine_type=w.kind, payment_timing="prepay")
    w.member = owner(f"{slug}-m")
    row = review.send_quote(job(w, member=w.member), w.staff, estimated_minutes=20)
    if stage == "approved" and state == "none":
        return w, row, None  # approving a pay-at-completion quote queues it, so the quote stays open
    row = review.approve_quote(row, w.member, digest=row.quote_digest)
    payment = charges(row).first()
    if payment is not None:
        _before(payment, w, state)
    if stage == "approved":
        _after(payment, w, state)
        return w, MachineServiceRequest.objects.get(pk=row.pk), payment
    if state != "none":
        row = review.promote_prepaid(row) or row  # an unpaid charge leaves the quote where it was
    if stage != "accepted":
        row = start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    if stage.startswith("failed"):
        cause = stage.removeprefix("failed_").replace("unknown", "")
        row = fail(row, w.staff, reason="Run failed", percent_complete=50, actual_minutes=5, consumptions=[],
                   code="other", fault=cause)
    _after(payment, w, state)
    return w, MachineServiceRequest.objects.get(pk=row.pk), payment
