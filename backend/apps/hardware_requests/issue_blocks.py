"""Why an accepted request could not be issued right now, asked before the tools leave the shelf.

The kiosk loads a request, may lose its connection, and records the issue offline; the server then refuses it at sync,
when the tools are gone. The work package therefore carries the borrower-side refusals of `handover_workflow.issue_request`
(screens-09-r3 F4). Reads only: it never raises a charge, and the issue itself still runs every gate.
"""

from rest_framework.exceptions import APIException

from apps.hardware_requests import guest_lending
from apps.hardware_requests.loan_charges_issue import blocking_deposit_unpaid, deposit_unpaid
from apps.hardware_requests.loan_eligibility import require_no_overdue_block
from apps.hardware_requests.models import HardwareRequest

DEPOSIT_DUE = "deposit_due"
GUEST_PASS = "guest_pass"
OVERDUE = "overdue"
ISSUE_BLOCKS = (DEPOSIT_DUE, GUEST_PASS, OVERDUE)


def issue_blocked_reason(request):
    """One of `ISSUE_BLOCKS`, or "" when nothing about the borrower stops the issue. Same order as the workflow."""
    if request.status != HardwareRequest.Status.ACCEPTED:
        return ""
    if blocking_deposit_unpaid(request):
        return DEPOSIT_DUE
    try:
        guest_pass = guest_lending.guest_issue_pass(request)
        if guest_pass is not None:
            guest_lending.require_deposit_possible(request, guest_pass)
            if guest_lending.pass_entitlements(guest_pass).borrow == "full_with_deposit" and deposit_unpaid(request):
                return DEPOSIT_DUE
    except APIException:
        return GUEST_PASS
    try:
        require_no_overdue_block(None if request.anonymous_idempotency_key_fingerprint else request.requester,
                                 request.makerspace, contact_key=request.anonymous_payload_fingerprint)
    except APIException:
        return OVERDUE
    return ""
