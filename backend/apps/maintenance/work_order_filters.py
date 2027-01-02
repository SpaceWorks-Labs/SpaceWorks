"""Queue filters for the work-order list (UX-PRO-FIX-2, DEEP-UX-4 follow-up 2).

`id` opens one order (a stable deep link, whatever its status or page); `q` searches the title
or number. Both only NARROW the rows `visible()` already scoped to the actor. `status_counts`
counts every status under these filters (and the machine filter) before the status tab narrows.
"""
from django.db.models import Count, Q
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import ValidationError

from apps.core.ascii_int import ascii_int

from .models import WorkOrder
from .repairs.authority import assigned_q, visible_issues

QUEUE_PARAMETERS = [
    OpenApiParameter("id", int, required=False, description="Only this work order (a stable link)."),
    OpenApiParameter("q", str, required=False, description="Title contains this text, or `#<number>`."),
    OpenApiParameter("assignee", str, required=False, enum=["me"],
                     description="`me`: only orders assigned to the caller, leaving out an order whose repair "
                                 "issue is already in the caller's My jobs (no duplicate). An issue's order "
                                 "assigned directly still lists. persona-fx-machines F11, r2 F1."),
]


def narrow_orders(rows, params, actor=None, space=None):
    if raw := params.get("id"):
        order_id = ascii_int(raw)
        if order_id is None:
            raise ValidationError({"id": gettext("Must be a whole number.")})
        rows = rows.filter(pk=order_id)
    if term := (params.get("q") or "").strip()[:100]:
        match = Q(title__icontains=term)
        if order_id := ascii_int(term.lstrip("#")):
            match |= Q(pk=order_id)
        rows = rows.filter(match)
    if params.get("assignee") == "me":
        rows = rows.filter(assignee_id=getattr(actor, "pk", None))
        if actor is not None:
            # Subquery, not exclude(assigned_q(..., prefix="issue__")): excluding across the multi-valued
            # assignments relation inverts badly (r2 F1, amends decision 2167).
            # Only issues the caller can see are in their My jobs; any other issue's order must list.
            rows = rows.exclude(issue__pk__in=visible_issues(actor, space).filter(assigned_q(actor)).values("pk"))
    return rows


def status_counts(rows):
    counts = dict.fromkeys(WorkOrder.Status.values, 0)
    for row in rows.order_by().values("status").annotate(n=Count("id", distinct=True)):
        counts[row["status"]] = row["n"]
    return counts
