"""Payee/payout money is session-only (decisions 219d, 224c).

An API client, a personal access token or an OAuth app connection never reads what was paid to
a person: event payouts, reimbursements, prize payouts and everything derived from them
(`payouts`, `budget_left`, `net`). One predicate and one refusal so every surface agrees.
"""
from rest_framework.exceptions import PermissionDenied
from django.utils.translation import gettext

# Report keys whose rows are payout money without a literal "payout" column.
# `receipts-payments` folds payouts into its `payments` and `closing` columns (226g).
PAYOUT_REPORT_KEYS = frozenset({"prizes-owed", "event-finance", "receipts-payments"})
# Derived from payouts: a caller without a full session loses these along with `payouts`.
PAYOUT_DERIVED_COLUMNS = ("payouts", "money_out", "net", "budget_left")


def own_payout_session(request):
    """Decision 2458: a person reads their OWN payout and payee data in a browser session or on their own device in
    the native app, never through an API client, a personal access token or an OAuth app connection."""
    return getattr(request, "api_client", None) is None and getattr(request, "person_credential", None) is None


def full_session(request):
    """No API client, person credential or native device grant (decision 226g)."""
    from apps.accounts.native_session import is_native_session
    return own_payout_session(request) and not is_native_session(getattr(request, "user", None))


def _refusal(detail=None):
    return PermissionDenied({"detail": detail or gettext("Payout money needs an interactive session."),
                             "code": "full_session_required"})


def require_full_session(request, detail=None):
    """``detail`` is the sentence of a screen that is guarded for the money behind it, not for a payout of its own."""
    if not full_session(request):
        raise _refusal(detail)


def require_own_payout_session(request):
    if not own_payout_session(request):
        raise _refusal()


def is_payout_report(definition):
    return definition.key in PAYOUT_REPORT_KEYS or any("payout" in name for name in definition.fields)


def strip_payout_columns(rows):
    return [{key: value for key, value in row.items() if key not in PAYOUT_DERIVED_COLUMNS} for row in rows]
