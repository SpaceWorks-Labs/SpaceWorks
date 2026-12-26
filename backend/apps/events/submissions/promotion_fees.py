"""B04-F6: a promoted project's entry fee is put back after the publish closed it."""
from apps.payments.constants import PAID_PAYMENT_STATUSES

from .entry_fees import entry_fee


def reopen_entry_fees(*, event, projects, actor):
    """Publishing closed each not-shortlisted project's fee: withdraw the open refund case, or raise the
    voided charge again. Returns the projects whose fee staff already refunded or approved to refund."""
    from apps.events.programme_charges import find_charge, raise_charge
    from apps.payments.models import Payment, RefundCase
    from apps.payments.refund_policy import unrefunded_balance
    from apps.payments.services_refund_cases import void_reversed_due_case
    refunded = []
    for project in projects:
        payment = find_charge(event, "submission_fee", project.pk)
        if payment is None:
            continue
        if payment.status == Payment.Status.CANCELED:
            amount = entry_fee(event)
            if amount:
                raise_charge(event=event, subject_type="submission_fee", subject_id=project.pk,
                             member=project.team.leader, amount=amount, actor=actor,
                             audit_action="event.submission.fee_raised",
                             target={"type": "project", "id": project.pk, "label": "Project entry fee"})
        elif payment.status in PAID_PAYMENT_STATUSES:
            void_reversed_due_case(payment, reason_code="not_shortlisted", actor=actor, reason="project_promoted")
            if unrefunded_balance(payment) < payment.amount or RefundCase.objects.filter(
                    payment=payment, separate_capture=False,
                    status__in=(RefundCase.Status.APPROVED, RefundCase.Status.APPROVAL_FAILED)).exists():
                refunded.append(project.pk)
    return refunded
