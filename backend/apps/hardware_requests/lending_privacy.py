"""Who is told WHY a borrower cannot borrow. Every answer to a person passes through here.

Only someone who may manage members is told an exact rule about the borrower. Everybody else reads the codes named
in `PUBLIC_CODES` (what the handover staff act on themselves); any other borrower code, including one added later,
is the same neutral sentence and code: the request panel and kiosk package (`reason_for`), the issue and handout
calls (`private_refusals`), and replay prepare, result and recovery (`shown_code`). Audit and stored replay codes
keep the exact rule.
"""
from contextlib import contextmanager

from django.utils.translation import gettext
from rest_framework.exceptions import APIException, PermissionDenied

from apps.accounts import rbac
from apps.accounts.account_obligations import AccountDeletionPending
from apps.groupings.eligibility import EligibilityRefused
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
from apps.hardware_requests.workflow_errors import RequesterBlocked
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.presence.guard import MemberPresenceRequired, PresenceRequired, WaiverAcceptanceRequired

LENDING_RULES = "lending_rules"
# Issue block reasons everybody who hands over may read.
PUBLIC_REASONS = frozenset({
    "deposit_due", "guest_pass", "waiver_missing", "not_checked_in", "item_archived", "event_only", "overdue",
    "borrow_limit", LENDING_RULES,
})
# Replay codes: about the command, the operator, the items or the server, or what staff act on themselves.
PUBLIC_REPLAY_CODES = frozenset({
    "rate_limited", "invalid_command", "idempotency_conflict", "command_expired", "clock_skew", "lease_expired",
    "station_revoked", "session_mismatch", "feature_disabled", "module_disabled", "permission_revoked",
    "predecessor_missing", "predecessor_pending", "predecessor_failed", "evidence_missing", "evidence_invalid",
    "claim_in_progress", "unsupported_operation_version", "qr_revoked", "qr_mismatch", "request_state_changed",
    "loan_state_changed", "deposit_unsettled", "guest_pass_required", "guest_pass_no_borrow",
    "guest_pass_on_site_only", "guest_pass_deposit_required", "presence_expired", "waiver_required",
    "overdue_block", "event_only_product", "box_scan_required", "box_mismatch", "inventory_unavailable",
    "storage_unavailable", "server_unavailable", "target_missing", "domain_invalid",
})
PUBLIC_CODES = PUBLIC_REASONS | PUBLIC_REPLAY_CODES | {"waiver_acceptance_required", "presence_required"}
# Refusals that speak about the borrower; their code decides what is shown.
_BORROWER_REFUSALS = (
    MemberPresenceRequired, WaiverAcceptanceRequired, PresenceRequired, EligibilityRefused, RequesterBlocked,
    CommunityError, GuestPassError, AccountDeletionPending, OverdueLoanBlock,
)


def neutral_sentence():
    return gettext("The borrower doesn't meet the lending rules. Someone who manages members can check.")


class LendingRulesNotMet(APIException):
    status_code = 403
    default_code = LENDING_RULES

    def __init__(self):
        super().__init__({"code": LENDING_RULES, "detail": neutral_sentence()})


def may_see_rules(viewer, makerspace_id):
    return viewer is not None and rbac.can(viewer, rbac.Action.MANAGE_MEMBERS, makerspace_id)


def shown_code(viewer, makerspace_id, code):
    """The one decision: `code` itself if it is public or the viewer manages members, otherwise the neutral code."""
    if not code or code in PUBLIC_CODES or may_see_rules(viewer, makerspace_id):
        return code
    return LENDING_RULES


reason_for = shown_code


def _borrower_code(exc):
    """The code of a refusal that concerns the borrower, or None for any other failure."""
    if isinstance(exc, PermissionDenied) and getattr(exc.detail, "get", None):
        code = str(exc.detail.get("code", ""))
        if code == "member_account_required":
            return code
    if not isinstance(exc, _BORROWER_REFUSALS):
        # An issue gate marked it with the reason it refused for (`require_issue_demands`).
        return getattr(exc, "block_reason", None) if isinstance(exc, APIException) else None
    if isinstance(exc, (CommunityError, GuestPassError)):
        return exc.error_code
    if isinstance(exc, APIException):
        return str(exc.default_code)
    return getattr(exc, "code", "requester_blocked")


@contextmanager
def private_refusals(viewer, makerspace_id):
    """Turn a refusal that says something personal about the borrower into the neutral one."""
    try:
        yield
    except Exception as exc:
        code = _borrower_code(exc)
        if code is None or shown_code(viewer, makerspace_id, code) == code:
            raise
        raise LendingRulesNotMet() from exc
