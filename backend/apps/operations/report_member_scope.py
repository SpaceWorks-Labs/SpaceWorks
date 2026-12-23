"""Decision 963: aggregates for a unit- or grouping-limited viewer are computed over THEIR members only.

A count of "all members" is itself a disclosure (existence and size) for staff who may only see part of the
community. `member_ids` returns None for everyone the scope never narrows (superadmin, organisation grant,
no scope row, switch off), so an unrestricted viewer's numbers are unchanged. For a narrowed viewer the builders
filter their member-derived counts to the returned membership ids and add `scope_meta()` so the report says so.
"""
from apps.accounts.rbac import Action
from apps.makerspaces import member_unit_scope

#: Reports whose builders take `actor` to narrow member-derived counts (the runner passes it for these keys).
SCOPED_MEMBER_REPORT_KEYS = frozenset({
    "member-activity", "membership-renewals", "membership-bridge", "member-card-issuance",
    "community-engagement", "communications-health", "membership-monthly-summary",
    "membership-win-back", "membership-breakdown", "membership-expiry-calendar",
    "membership-applications-funnel", "member-register", "join-funnel", "presence-activity",
    "presence-activity-hours", "presence-top-visitors", "booking-top-members", "overdue-by-borrower",
    "overdue-loans", "longest-loans", "qr-scan-actors", "membership-growth", "member-retention",
    "active-loans", "returns", "top-borrowers", "machine-sessions", "machine-session-flagged",
    "machine-usage-members", "certification-holders", "event-machine-use", "roster-export",
    "guest-passes-export", "volunteer-hours-export", "minors-consent-export", "membership-renewal-forecast",
    "membership-approval-times", "membership-unit-league", "membership-level-league",
    "booking-reservations", "booking-answers", "event-registrations",
})


SCOPED_MONEY_REPORT_KEYS = frozenset({
    "payment-cash-book", "accounting-journal", "subscription-income", "receipts-payments",
    "cash-in-hand", "membership-revenue-by-plan", "membership-revenue",
    "payments-ageing", "revenue-over-time", "cash-book",
    "payment-reconciliation", "refunds", "payments-ledger", "money-methods",
})


def member_ids(actor, makerspace_id, action=Action.MANAGE_MEMBERS):
    """None = the whole space; otherwise the set of community membership ids the viewer may see."""
    if actor is None or makerspace_id is None:
        return None
    return member_unit_scope.allowed_member_ids(actor, makerspace_id, action)


def scope_meta(ids):
    if ids is None:
        return {}
    return {"scope": "in_scope_members",
            "scope_note": "Computed only over the members in your unit or grouping scope, not the whole space."}
