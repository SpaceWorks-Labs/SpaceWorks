"""Round-5 reviewed lifecycle commands (decisions 593, 607, 614, 621, 625).

Each row pins the controller's declared status and the owning service's audit
actions. Nothing here is learned from a response. Refusals are decided rules:
module-off first, 403 for local staff without the action (593), 409
`invalid_transition` for a refused state change (607), 400 for invalid input,
404 for an absent object and the no-standing answer (481/494) on routes that
name their makerspace in the path. Mounts are discovered through the live
resolver, so aliases are included and a retired controller fails the join test.
"""
from dataclasses import dataclass
from functools import lru_cache

from tests.census.completion_contracts_census_D11 import identity
from tests.census.input_inventory_census_D09 import operations

REVIEW = "apps.hardware_requests.review_views."
HANDOVER = "apps.hardware_requests.handover_views."
DEPTH = "apps.hardware_requests.loan_depth_views."
PROBLEMS = "apps.operations.views_problem_reports."


@dataclass(frozen=True)
class Command:
    family: str
    owner: str
    status: int
    audits: tuple          # exact ordered audit actions of one success
    # Optional feature switch. Existing problem reports remain triageable until settled.
    gate: str
    # Refusal kinds proven in an independent world each. Allowed values:
    #   input   - dict poison on `poison` field -> 400 with the exact field code
    #   state   - real service-built incompatible state -> 409 invalid_transition
    #   action  - local staff without the action -> 403 permission_denied (593)
    #   absent  - absent object id -> 404 not_found
    #   tenant  - staff of another makerspace -> 404 (browser) / 403 (native), 494/524
    refusals: tuple
    poison: tuple = ()     # (field, drf_code)
    method: str = "POST"
    # Audit rows the notification worker adds AFTER the command's own rows (actor-less, so outside the per-row owner
    # check): exact ordered actions, measured on the eager worker. A changed fan-out fails the exact delta.
    notices: tuple = ()
    # Whether the route names its makerspace (decides the no-standing answer).
    tenant_path: bool = False
    after_notices: tuple = ()  # Post-commit workflow audit rows with the command actor.


INTENTS = ("notification.intent_created", "notification.intent_created")  # measured in ib1r-8

COMMANDS = (
    Command("lending_review", REVIEW + "AcceptRequestView", 200, ("request.accepted",), "",
            ("input", "state", "action"), ("accepted_quantities", "not_a_list"), notices=INTENTS),
    Command("lending_review", REVIEW + "RejectRequestView", 200, ("request.rejected",), "",
            ("input", "state", "action"), ("reason", "invalid"), notices=INTENTS),
    Command("lending_handover", HANDOVER + "AssignBoxView", 200, ("box.assigned", "box.scanned"),
            "", ("input", "state", "action"), ("box_code", "invalid")),
    Command("lending_review", DEPTH + "StaffRequestCancelView", 200, ("request.cancelled",), "",
            ("input", "state", "action", "tenant"), ("reason", "invalid"), notices=INTENTS, tenant_path=True,
            after_notices=("loan.charge_checked",)),
    Command("problem_reports", PROBLEMS + "ProblemReportResolveView", 200,
            ("problem_report.triaged", "public_problem.resolved"),
            "inventory.self_checkout", ("absent", "action", "tenant"), tenant_path=True),
    Command("problem_reports", PROBLEMS + "ProblemReportTriageView", 200, ("problem_report.triaged",),
            "inventory.self_checkout", ("input", "state", "action", "tenant"), ("outcome", "invalid_choice"), tenant_path=True),
)
BY_OWNER = {(row.owner, row.method): row for row in COMMANDS}

# Same-module writes that this round does NOT certify, each with the missing fact.
# They remain ordinary D11 gaps in the guard; this table only documents the reason.
NAMED_GAPS = {
    HANDOVER + "IssueRequestView": "needs a staged issue photo (storage head/finalize), a box scan and kit checklist.",
    HANDOVER + "ReturnRequestView": "needs an issued loan, a return photo and per-item resolutions through storage finalize.",
    HANDOVER + "SetReturnDueView": "effective deadline is capped by guest_lending.cap_due; the exact capped value needs its own oracle.",
    DEPTH + "MemberRequestWithdrawView": "member-addressed route; needs the member client contract and the withdrawals feature world.",
    DEPTH + "MemberWaitlistView": "member-addressed join needs a sold-out product and the waitlist feature world.",
}


@lru_cache(maxsize=1)
def mounted():
    return tuple((op, BY_OWNER[(op.view_key, op.method)]) for op in operations()
                 if (op.view_key, op.method) in BY_OWNER)


def credited_identities():
    """D11 identity tuples of every mounted round-5 command (all aliases)."""
    return {identity(operation) for operation, _command in mounted()}
