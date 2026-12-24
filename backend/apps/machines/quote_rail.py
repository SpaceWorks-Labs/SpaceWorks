"""Closing an expired quote's checkout outside the workflow's locks (decision 2198)."""
from apps.machines.models import MachineServiceRequest

Status = MachineServiceRequest.Status


def close_expired_quote_rail(service_request, now):
    """Close an expired prepaid quote's page BEFORE any lock; the locked step re-checks everything."""
    from apps.machines.job_charges import SUBJECT
    from apps.payments.models import Payment
    from apps.payments.reconciliation_rail import close_rail_unlocked
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    row = type(service_request).objects.filter(
        pk=service_request.pk, status=Status.QUOTED, prepay=True, quote_approved_at__isnull=False,
        quote_expires_at__lte=now).first()
    if row is None:
        return None
    payment = Payment.objects.filter(makerspace_id=row.makerspace_id, subject_type=SUBJECT, subject_id=row.pk,
                                     status=Payment.Status.PENDING).first()
    if payment is None:
        return None
    assert_write_allowed(row.makerspace_id)
    return close_rail_unlocked(payment, require_remote_close=True)
