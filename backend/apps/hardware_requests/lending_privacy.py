"""Who is told WHY a borrower cannot borrow. Every answer to a person passes through here.

Only someone who may manage members is told an exact rule about the borrower, and a role limited to one unit only
about the people of that unit (decision 963). Everybody else reads the codes named
in `PUBLIC_CODES` (what the handover staff act on themselves); any other borrower code, including one added later,
is the same neutral sentence and code: the request panel and kiosk package (`reason_for`), the accept, issue and
handout calls (`private_refusals`), what staff do for a person outside lending (`refusals_about`: bookings, events,
machine jobs), and replay prepare, result and recovery (`shown_code`). The borrower themself always reads the exact
rule. Audit and stored replay codes keep it too.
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
from apps.makerspaces.member_unit_scope import is_narrowed, user_in_scope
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
    "return_recorded_meanwhile", "handout_recorded_meanwhile",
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


def neutral_person_sentence():
    """The same outside lending: a booking, an event registration, a machine job."""
    return gettext("This person doesn't meet the rules for this. Someone who manages members can check.")


def neutral_team_sentence():
    """One member of a team stands in the way: neither who nor why."""
    return gettext("A member of this team can't take part right now. Someone who manages members can check.")


def about_person(error, code):
    """Mark an API error of another kind as saying something personal, so the masks below recognise it."""
    error.block_reason = code
    return error


class LendingRulesNotMet(APIException):
    status_code = 403
    default_code = LENDING_RULES

    def __init__(self, sentence=None):
        super().__init__({"code": LENDING_RULES, "detail": sentence or neutral_sentence()})

    def __str__(self):  # `/control/` prints the error itself
        return str(self.detail["detail"])


def may_see_rules(viewer, makerspace_id):
    return viewer is not None and rbac.can(viewer, rbac.Action.MANAGE_MEMBERS, makerspace_id)


def shown_code(viewer, makerspace_id, code, borrower_id=None):
    """The one decision: `code` itself if it is public, the viewer is the borrower or manages them; otherwise the
    neutral code. `borrower_id` may be a callable, asked only when the answer depends on who it is."""
    if not code or code in PUBLIC_CODES:
        return code
    manages = may_see_rules(viewer, makerspace_id)
    limited = manages and is_narrowed(viewer, makerspace_id, rbac.Action.MANAGE_MEMBERS)
    if manages and not limited:
        return code
    owner = borrower_id() if callable(borrower_id) else borrower_id
    if owner is not None and getattr(viewer, "pk", None) == owner:
        return code
    if limited and owner is not None and user_in_scope(viewer, makerspace_id, owner, rbac.Action.MANAGE_MEMBERS):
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
def private_refusals(viewer, makerspace_id, borrower_id=None, *, sentence=None):
    """Turn a refusal that says something personal about the borrower into the neutral one, unless `viewer` may read
    it (`shown_code`). Without a viewer it is neutral."""
    try:
        yield
    except Exception as exc:
        code = _borrower_code(exc)
        if code is None or shown_code(viewer, makerspace_id, code, borrower_id) == code:
            raise
        raise LendingRulesNotMet(sentence) from exc


@contextmanager
def refusals_about(viewer, makerspace_id, person):
    """`private_refusals` for what `viewer` does for `person` outside lending. Without a viewer (the server's own
    work) or without a person nobody else is told anything, so the refusal stays exact."""
    if viewer is None or person is None:
        yield
        return
    with private_refusals(viewer, makerspace_id, person.pk, sentence=neutral_person_sentence()):
        yield


def refusals_in_team(viewer, makerspace_id, member):
    """For one member of a team while `viewer` acts for the whole team (decision 2408). The member reads their own
    reason. Without a viewer it is neutral, because a team-mate or mentor may read it later."""
    return private_refusals(viewer, makerspace_id, member.pk, sentence=neutral_team_sentence())


def handover_borrower_id(makerspace_id, payload):
    """The borrower a kiosk command is about: named in it, or the requester of the request it names."""
    from apps.hardware_requests.models import HardwareRequest

    return payload.get("borrower_id") or HardwareRequest.objects.filter(
        makerspace_id=makerspace_id, pk=payload.get("request_id")).values_list("requester_id", flat=True).first()
