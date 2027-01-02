from django.utils.translation import gettext

from apps.core.lock_order import lock_related_makerspaces
from apps.accounts.account_obligations import AccountDeletionPending, lock_obligation_owner
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import RequesterBlocked


def lock_active_borrower(makerspace, borrower):
    return require_active_borrower(makerspace, lock_obligation_owner(borrower))


def require_active_borrower(makerspace, borrower):
    """The same refusals as `lock_active_borrower`, without its lock: for a question, not for a change."""
    if borrower.deletion_requested_at is not None:
        raise AccountDeletionPending()
    # The confirmed-contact principal is deliberately inactive. Its standing is
    # handled by the contact admission path and keyed to the verified contact.
    if borrower.pk != makerspace.anonymous_requester_id and (
        not borrower.is_active or borrower.access_status != borrower.AccessStatus.ACTIVE
    ):
        raise RequesterBlocked(gettext("The borrower is no longer in good standing."))
    return borrower


def constraint_name(exc):
    diag = getattr(getattr(exc, "__cause__", None), "diag", None)
    return getattr(diag, "constraint_name", "") or ""


def locked_request(request):
    # Nullable FKs must not be select_related under SELECT FOR UPDATE in Postgres.
    return (
        lock_related_makerspaces(
            HardwareRequest.objects.select_related('makerspace', 'requester')
            .filter(pk=request.pk), role="write",
        ).select_for_update(of=('self', 'requester')).get()
    )
