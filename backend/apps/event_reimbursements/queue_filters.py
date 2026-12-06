"""Staff reimbursement queues: a validated ``?state=`` filter and per-state counts.

Counts cover every row the list already shows (drafts, and claims still open for editing, are
never listed), taken before the state filter so each queue tab can show its size in one request.
"""
from django.db.models import Count
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter

from apps.payments.event_payouts.errors import require

REQUEST_QUEUE_STATES = ("requested", "waitlisted", "awarded", "declined", "withdrawn", "expired")
CLAIM_QUEUE_STATES = ("submitted", "under_review", "returned_for_info", "approved", "partially_approved",
                      "rejected", "withdrawn", "expired")


def state_parameter(states):
    return OpenApiParameter("state", OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
        description="Comma-separated states to list: " + " | ".join(states) + ". Omit for every state.")


def filtered(request, rows, states):
    """Return ``(rows filtered by ?state=, state_counts over the unfiltered rows)``; unknown states are a 400."""
    raw = request.query_params.get("state", "")
    wanted = tuple(dict.fromkeys(value.strip() for value in raw.split(",") if value.strip()))
    require(all(value in states for value in wanted), "invalid_filter", status=400)
    counts = dict.fromkeys(states, 0)
    counts.update(rows.order_by().values_list("state").annotate(total=Count("pk")))
    return (rows.filter(state__in=wanted) if wanted else rows), counts
