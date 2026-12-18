"""One lifecycle seam for evidence-backed direct and public loans; imports stay silent."""
from apps.accounts import rbac
from apps.audit import services as audit
from apps.audit.models import AuditLog
from .models import HardwareRequest, PublicToolLoan


def notify(loan, event, *, actor, verified_contact=False):
    row = rbac.scope_notification_policy(HardwareRequest.objects.select_for_update(),
        makerspace_id=loan.makerspace_id).get(pk=loan.request_id)
    # Only an authenticated mailbox proof or the checkout's confirmed contact may
    # establish compatibility mail. A typed desk address is never a proof.
    if event == "issued" and (verified_contact or (
        not row.anonymous_idempotency_key_fingerprint and row.requester.email_verified_at
        and row.requester.email == row.requester_contact_email
    )):
        row.requester_contact_verified = True
        row.save(update_fields=["requester_contact_verified"])
    from .notifications_p2_requests import notify_request, request_revision
    version = request_revision(row)
    receipt = rbac.scope_notification_policy(AuditLog.objects.all(), makerspace_id=row.makerspace_id).filter(
        action="loan.lifecycle_confirmed", target_type=row._meta.label_lower, target_id=str(row.pk),
        meta__loan_id=loan.pk, meta__event=event, meta__revision=version).first()
    if receipt is None:
        receipt = audit.record(actor, "loan.lifecycle_confirmed", makerspace=row.makerspace, target=row,
            meta={"loan_id": loan.pk, "source": loan.source, "event": event, "revision": version})
    return notify_request(row, event, provenance={"loan_id": loan.pk, "loan_source": loan.source,
        "lifecycle_receipt_id": receipt.pk})


def provenance_valid(envelope, row):
    loan = rbac.scope_notification_policy(PublicToolLoan.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.context.get("loan_id"), request=row,
        source=envelope.context.get("loan_source")).first()
    receipt = rbac.scope_notification_policy(AuditLog.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.context.get("lifecycle_receipt_id"),
        action="loan.lifecycle_confirmed", target_type=row._meta.label_lower, target_id=str(row.pk)).first()
    if not loan or not receipt or receipt.meta != {
        "loan_id": loan.pk, "source": loan.source, "event": envelope.event, "revision": envelope.revision,
    }:
        return False
    if loan.source == PublicToolLoan.Source.ADMIN_DIRECT:
        action = rbac.Action.ISSUE_DIRECT_LOAN if envelope.event == "issued" else rbac.Action.RETURN_REQUEST
        return bool(receipt.actor and rbac.can(receipt.actor, action, row.makerspace_id))
    return (receipt.actor_id == row.requester_id or (
        receipt.actor_id is None and bool(row.anonymous_idempotency_key_fingerprint)
        and row.requester_contact_verified))
