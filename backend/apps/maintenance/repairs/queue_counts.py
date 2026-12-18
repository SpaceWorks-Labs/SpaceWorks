"""Per-state counts for the staff repairs queue (DEEP-UX-4): taken before the state filter."""

from django.db.models import Count

from .models_issues import IssueReport


def state_counts(rows):
    counts = {row["state"]: row["n"] for row in rows.order_by().values("state").annotate(n=Count("id", distinct=True))}
    return {value: counts.get(value, 0) for value in IssueReport.State.values}
