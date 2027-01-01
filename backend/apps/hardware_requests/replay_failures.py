"""Safe, bounded protocol failures. Never return or persist raw exception text."""

from django.http import Http404
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.evidence.storage import EvidenceObjectValidationError, StorageUnavailable
from apps.groupings.eligibility import EligibilityRefused
from apps.hardware_requests import workflow_errors as errors
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
from apps.inventory.availability import InsufficientStock
from apps.inventory.event_only import EventOnlyProduct
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.presence.guard import MemberPresenceRequired, PresenceRequired, WaiverAcceptanceRequired


CATALOG = {
    "rate_limited": (429, "Replay rate limit exceeded."),
    "invalid_command": (400, "Invalid replay envelope or domain payload."),
    "idempotency_conflict": (409, "This command identity or stream position has a different payload."),
    "command_expired": (409, "The command is too old or its lease has expired."),
    "clock_skew": (400, "The command timestamp is too far in the future."),
    "lease_expired": (403, "The operator lease is expired or revoked."),
    "station_revoked": (403, "The Station credential is disabled or rotated."),
    "session_mismatch": (403, "The Station session or command owner does not match."),
    "feature_disabled": (404, "This kiosk feature is turned off."),
    "module_disabled": (404, "A required kiosk module is turned off."),
    "permission_revoked": (403, "The operator no longer has permission for this operation."),
    "predecessor_missing": (409, "The immediate predecessor is missing or belongs to another stream."),
    "predecessor_pending": (409, "The preceding command has not succeeded yet."),
    "predecessor_failed": (409, "The preceding command failed."),
    "evidence_missing": (409, "The evidence has not been uploaded."),
    "evidence_invalid": (400, "The evidence is invalid, expired or already consumed."),
    "claim_in_progress": (409, "Another caller is executing this command."),
    "unsupported_operation_version": (400, "This replay operation or version is unsupported."),
    "qr_revoked": (409, "The scanned QR is no longer active in this makerspace."),
    "qr_mismatch": (400, "The scanned QR does not match this handover."),
    "request_state_changed": (409, "The request is no longer in the required state."),
    "loan_state_changed": (409, "The direct loan is no longer in the required state."),
    "return_recorded_meanwhile": (409, "Another return was recorded for this handover, which this one did not include."),
    "handout_recorded_meanwhile": (409, "A handout to this borrower was recorded after this one was made."),
    "deposit_unsettled": (409, "The blocking deposit must be settled before issue."),
    "guest_pass_required": (403, "The borrower needs an active guest pass."),
    "guest_pass_no_borrow": (403, "The guest pass does not allow borrowing."),
    "guest_pass_on_site_only": (403, "The guest pass only allows on-site borrowing."),
    "guest_pass_deposit_required": (403, "The guest pass requires a deposit for this loan."),
    "presence_expired": (403, "The borrower needs an active presence session."),
    "membership_required": (403, "The borrower needs an active membership."),
    "waiver_required": (403, "The borrower must accept the current waiver."),
    # Borrower-side refusals: they fail this one handover and keep it for recovery; they never stop the Station
    # queue the way the operator-authority codes above do (persona-fx-lending-r2 F1).
    "requester_blocked": (403, "The borrower is restricted or suspended."),
    "overdue_block": (403, "The borrower has an overdue loan; new loans are paused."),
    # What staff without the right to manage members are told instead of the personal codes (`lending_privacy`).
    "lending_rules": (403, "The borrower does not meet the lending rules."),
    "eligibility_refused": (403, "The borrower does not meet the lending rules for an item on this handover."),
    "minor_refused": (403, "The rules for people under age do not allow this handover."),
    "event_only_product": (409, "An item on this handover is lent only through an event."),
    "box_scan_required": (400, "A recorded box scan is required before issue."),
    "box_mismatch": (400, "The box does not match this loan or is unavailable."),
    "inventory_unavailable": (409, "The requested inventory is no longer available."),
    "storage_unavailable": (503, "Evidence storage is temporarily unavailable."),
    "server_unavailable": (503, "Replay is temporarily unavailable. Retry the same command."),
    "target_missing": (400, "The handover target does not exist in this makerspace."),
    "domain_invalid": (400, "The current handover payload cannot be applied."),
}
TRANSIENT = {"storage_unavailable", "server_unavailable", "claim_in_progress", "predecessor_pending"}


class ReplayFailure(Exception):
    def __init__(self, code):
        self.code = code
        self.status, self.detail = CATALOG[code]
        super().__init__(self.detail)


def mapped_failure(exc, kind):
    if isinstance(exc, ReplayFailure):
        return exc
    if isinstance(exc, SurfaceOff):
        return ReplayFailure(f"{exc.kind}_disabled")
    if isinstance(exc, StorageUnavailable):
        return ReplayFailure("storage_unavailable")
    if isinstance(exc, EvidenceObjectValidationError):
        return ReplayFailure("evidence_missing" if exc.code == "missing" else "evidence_invalid")
    if isinstance(exc, GuestPassError) and exc.error_code.startswith("guest_pass_") and exc.error_code in CATALOG:
        return ReplayFailure(exc.error_code)
    if isinstance(exc, PermissionDenied) and getattr(exc.detail, "code", "") == "member_account_required":
        return ReplayFailure("requester_blocked")
    class_codes = (
        # The borrower's refusals come before `PermissionDenied`: that one is the operator's and stops the Station.
        (EligibilityRefused, "eligibility_refused"),
        (CommunityError, "minor_refused"),
        (EventOnlyProduct, "event_only_product"),
        (errors.DepositRequired, "deposit_unsettled"),
        (errors.EvidenceNotUploaded, "evidence_missing"),
        (InsufficientStock, "inventory_unavailable"),
        (PresenceRequired, "presence_expired"),
        (MemberPresenceRequired, "membership_required"),
        (WaiverAcceptanceRequired, "waiver_required"),
        (errors.RequesterBlocked, "requester_blocked"),
        (OverdueLoanBlock, "overdue_block"),
        (PermissionDenied, "permission_revoked"),
        (Http404, "target_missing"),
        (errors.BoxValidationError, "box_mismatch"),
        (errors.BoxUnavailable, "box_mismatch"),
        (ValidationError, "domain_invalid"),
    )
    for cls, code in class_codes:
        if isinstance(exc, cls):
            named = getattr(exc, "replay_code", None)
            return ReplayFailure(named if named in CATALOG else code)
    if isinstance(exc, APIException) and 400 <= exc.status_code < 500 and exc.status_code != 429:
        return ReplayFailure("permission_revoked" if exc.status_code in (401, 403) else "domain_invalid")
    if isinstance(exc, errors.WorkflowRefusal):
        codes = {"tool_qr_invalid": "qr_revoked", "tool_unavailable": "inventory_unavailable",
                 "evidence_invalid": "evidence_invalid", "evidence_expired": "evidence_invalid",
                 "evidence_used": "evidence_invalid"}
        code = exc.replay_code or codes.get(exc.code)
        if code in CATALOG:
            return ReplayFailure(code)
        if isinstance(exc, errors.InvalidTransition) and kind.startswith("direct_"):
            return ReplayFailure("loan_state_changed")
        return ReplayFailure("domain_invalid")
    return None
