"""Shared period filter; the legacy single-space builder was retired (line-operations-02-r2 F1, use reports_machine_usage_v2)."""
from django.db.models import Q


def _period_q(field, date_range):
    query = Q()
    if date_range:
        start, end = date_range
        if start is not None:
            query &= Q(**{f"{field}__gte": start})
        if end is not None:
            query &= Q(**{f"{field}__lt": end})
    return query
