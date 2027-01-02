from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.handover_workflow import (
    assign_box,
    issue_request,
    set_return_due,
)
from apps.hardware_requests.request_workflow import (
    accept_request,
    reject_request,
    submit_request,
)
from apps.hardware_requests.request_lifecycle import (
    cancel_request,
    expire_due_requests,
    expire_request,
)
from apps.hardware_requests.return_workflow import return_items
from apps.hardware_requests.lost_workflow import declare_lost
from apps.hardware_requests.renewal_workflow import renew_loan
from apps.hardware_requests.workflow_errors import (
    BoxUnavailable,
    BoxValidationError,
    DepositRequired,
    EvidenceNotUploaded,
    InvalidTransition,
    KitCountError,
    RequestValidationError,
    RequesterBlocked,
    ReturnValidationError,
)
from apps.audit.constants import REQUEST_CLOSED_WITH_ISSUE_ACTION

def close_returned_with_issue(request, actor, *, problem_report_id):
    """Record a confirmed issue on an already returned loan under the workflow lock."""
    if request.status != HardwareRequest.Status.RETURNED:
        raise InvalidTransition(gettext("Only a returned loan can be closed after triage."))
    request.status = HardwareRequest.Status.CLOSED_WITH_ISSUE
    request.closed_by = actor
    # Triage can happen later. Return charges use the recorded handover time.
    request.closed_at = request.closed_at or timezone.now()
    request.save(update_fields=["status", "closed_by", "closed_at", "updated_at"])
    audit.record(actor, REQUEST_CLOSED_WITH_ISSUE_ACTION, makerspace=request.makerspace,
                 target=request, meta={"problem_report_id": problem_report_id})


__all__ = [
    "BoxUnavailable",
    "BoxValidationError",
    "DepositRequired",
    "EvidenceNotUploaded",
    "InvalidTransition",
    "RequestValidationError",
    "RequesterBlocked",
    "ReturnValidationError",
    "accept_request",
    "assign_box",
    "cancel_request",
    "close_returned_with_issue",
    "declare_lost",
    "expire_due_requests",
    "expire_request",
    "issue_request",
    "reject_request",
    "return_items",
    "renew_loan",
    "set_return_due",
    "submit_request",
]
