"""What about the borrower stops an issue: one list of gates for the issue itself and for the kiosk's question before it.

The kiosk loads a request, may lose its connection, and records the issue offline; the server then refuses it at sync,
when the tools are gone. The work package therefore says beforehand what `handover_workflow.issue_request` would refuse
(screens-09-r3 F4). Both run `require_issue_gates`, so a gate added here reaches both and the order cannot differ
(screens-09-r4 F1). With an actor the gates are real: they may raise the deposit and lock the borrower. Without one they
only read.
"""

from rest_framework.exceptions import APIException

from apps.hardware_requests import guest_lending, loan_payments
from apps.hardware_requests.borrower_demands import require_issue_demands
from apps.hardware_requests.lending_privacy import reason_for
from apps.hardware_requests.loan_charges_issue import blocking_deposit_unpaid, deposit_unpaid
from apps.hardware_requests.loan_eligibility import require_no_overdue_block
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import RequesterBlocked
from apps.hardware_requests.workflow_utils import lock_active_borrower, require_active_borrower
from apps.inventory import availability
from apps.presence.guard import MemberPresenceRequired, PresenceRequired, WaiverAcceptanceRequired

DEPOSIT_DUE = "deposit_due"
GUEST_PASS = "guest_pass"
HANDOUT_DEMANDS = "handout_demands"  # names its own reason (`borrower_demands`)
NOT_CHECKED_IN = "not_checked_in"
BORROWER_BLOCKED = "borrower_blocked"
OVERDUE = "overdue"
BORROW_LIMIT = "borrow_limit"

# The three moments of an issue: before the evidence is read, with the request locked, and with the quantities known.
BEFORE_EVIDENCE = (DEPOSIT_DUE, GUEST_PASS, HANDOUT_DEMANDS, NOT_CHECKED_IN)
WITH_LOCKS = (BORROWER_BLOCKED, GUEST_PASS, HANDOUT_DEMANDS, NOT_CHECKED_IN, OVERDUE)
WITH_QUANTITIES = (BORROW_LIMIT,)
ISSUE_BLOCKS = tuple(dict.fromkeys(BEFORE_EVIDENCE + WITH_LOCKS + WITH_QUANTITIES))


class IssueBlocked(Exception):
    """A refusal found by reading, where the real gate would first have raised the deposit."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def _deposit(request, actor, lines):
    if actor is not None:
        loan_payments.require_deposit_settled(request, actor)
    elif blocking_deposit_unpaid(request):
        raise IssueBlocked(DEPOSIT_DUE)


def _guest(request, actor, lines):
    # Decision 223 (c): a pass holder's mode, waiver and deposit.
    if actor is not None:
        guest_lending.guest_issue_gate(request, actor)
        return
    guest_pass = guest_lending.guest_issue_pass(request)
    if guest_pass is not None:
        guest_lending.require_deposit_possible(request, guest_pass)
        if guest_lending.pass_entitlements(guest_pass).borrow == "full_with_deposit" and deposit_unpaid(request):
            raise IssueBlocked(DEPOSIT_DUE)


def _demands(request, actor, lines):
    require_issue_demands(request)


def _checked_in(request, actor, lines):
    guest_lending.require_checked_in(request)


def _borrower(request, actor, lines):
    (require_active_borrower if actor is None else lock_active_borrower)(request.makerspace, request.requester)


def _overdue(request, actor, lines):
    # Decision 2189: the borrower may have fallen overdue since submitting; refuse before anything changes.
    require_no_overdue_block(None if request.anonymous_idempotency_key_fingerprint else request.requester,
                             request.makerspace, contact_key=request.anonymous_payload_fingerprint)


def _limit(request, actor, lines):
    # Without lines it counts the whole accepted quantity, which is what an offline issue hands out.
    availability.enforce_request_borrow_limits(request, lines=lines)


_GATES = {DEPOSIT_DUE: _deposit, GUEST_PASS: _guest, HANDOUT_DEMANDS: _demands, NOT_CHECKED_IN: _checked_in,
          BORROWER_BLOCKED: _borrower, OVERDUE: _overdue, BORROW_LIMIT: _limit}


def require_issue_gates(request, actor, reasons, *, lines=None):
    """Run the named gates in order; each refuses with its own error."""
    for reason in reasons:
        _GATES[reason](request, actor, lines)


def issue_blocked_reason(request, viewer=None):
    """The first of `ISSUE_BLOCKS` that would refuse this accepted request now, or "" when none does. Reads only.

    A viewer who may not manage members gets `lending_rules` for the personal ones, unless it is about themself.
    """
    return reason_for(viewer, request.makerspace_id, _exact_reason(request), request.requester_id)


def _exact_reason(request):
    if request.status != HardwareRequest.Status.ACCEPTED:
        return ""
    for reason in ISSUE_BLOCKS:
        try:
            require_issue_gates(request, None, (reason,))
        except IssueBlocked as blocked:
            return blocked.reason
        except (APIException, RequesterBlocked, PresenceRequired, WaiverAcceptanceRequired,
                MemberPresenceRequired) as exc:
            return getattr(exc, "block_reason", reason)
    return ""
