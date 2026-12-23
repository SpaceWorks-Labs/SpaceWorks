"""backend-B18 (decision 2193): what happens to a job's money on reject, changes, re-quote, reprint and cancel."""
import pytest

from apps.machines import role_scope, service_workflow_review as review
from apps.machines.models import MachineServiceRequest, MakerspaceMachineTypePolicy
from apps.machines.service_workflow import cancel, create_reprint, fail, reject, start
from apps.machines.service_errors import ServiceInvalidTransition
from apps.payments.models import Payment, RefundCase
from apps.payments.reconciliation import mark_offline
from tests.machines.d15_jobs_helpers import priced
from tests.machines.eta_helpers import approved, job, owner, world
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db
S = MachineServiceRequest.Status
SUBJECT = "machine_service_request"


def prepaid(slug, *, paid, queued=False):
    w = priced(world(slug))
    MakerspaceMachineTypePolicy.objects.create(makerspace=w.space, machine_type=w.kind, payment_timing="prepay")
    member = owner(f"{slug}-m")
    row = review.send_quote(job(w, member=member), w.staff, estimated_minutes=20)
    row = review.approve_quote(row, member, digest=row.quote_digest)
    payment = Payment.objects.get(subject_type=SUBJECT, subject_id=row.pk)
    if paid:
        mark_offline(payment, w.staff, settlement=settlement_details())
        if queued:
            row = review.promote_prepaid(row)
    return w, member, row, payment


def test_rejecting_a_prepaid_job_voids_the_unpaid_charge():
    w, _, row, payment = prepaid("b18-reject-pending", paid=False)
    reject(row, w.staff, reason="Not safe to cut")
    payment.refresh_from_db()
    assert payment.status == Payment.Status.CANCELLED


def test_rejecting_a_paid_prepaid_job_opens_the_refund_case():
    w, _, row, payment = prepaid("b18-reject-paid", paid=True)
    reject(row, w.staff, reason="Not safe to cut")
    case = RefundCase.objects.get(payment=payment)
    assert case.reason_code == RefundCase.ReasonCode.STAFF_CANCELLED
    payment.refresh_from_db()
    assert payment.status != Payment.Status.CANCELLED


@pytest.mark.parametrize("command", ["request_changes", "send_quote"])
def test_a_settled_job_cannot_be_sent_back_or_repriced(command):
    w, _, row, _ = prepaid(f"b18-settled-{command[:3]}", paid=False)
    mark_offline(Payment.objects.get(subject_type=SUBJECT, subject_id=row.pk), w.staff,
                 settlement=settlement_details())
    MachineServiceRequest.objects.filter(pk=row.pk).update(quote_approved_at=None)
    row.refresh_from_db()
    with pytest.raises(ServiceInvalidTransition) as refused:
        if command == "request_changes":
            review.request_changes(row, w.staff, code="other", message="Again please")
        else:
            review.send_quote(row, w.staff, estimated_minutes=40)
    assert "already settled" in str(refused.value.detail)
    assert Payment.objects.filter(subject_type=SUBJECT).count() == 1


def _failed_run(w, row, fault):
    start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    return fail(row, w.staff, reason="Run failed", percent_complete=50, actual_minutes=5, consumptions=[],
                code="other", fault=fault)


def test_a_reprint_after_a_members_fault_is_charged_again():
    w, _, row, _ = prepaid("b18-reprint-member", paid=True, queued=True)
    rerun = create_reprint(_failed_run(w, row, "member"), w.staff)
    assert rerun.prepay is False


def test_cancelling_a_running_rerun_opens_the_case_on_the_originals_payment():
    w, _, row, payment = prepaid("b18-rerun-cancel", paid=True, queued=True)
    failed = _failed_run(w, row, "space")
    rerun = MachineServiceRequest.objects.filter(reprint_of=failed).first() or create_reprint(failed, w.staff)
    assert rerun.prepay is True
    start(rerun, w.staff, role_scope.EXEMPT, machine_id=w.machines[1].pk)
    cancel(rerun, w.staff)
    assert RefundCase.objects.filter(payment=payment).exists()


def test_a_reprint_of_a_finished_job_is_not_covered():
    w = world("b18-reprint-done")
    row = approved(w, 10, created=-5)
    failed = _failed_run(w, row, "member")
    assert create_reprint(failed, w.staff).prepay is False
