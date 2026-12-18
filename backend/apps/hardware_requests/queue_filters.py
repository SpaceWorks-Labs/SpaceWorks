"""Narrowing filters for the staff request queues (DEEP-UX-1).

Each queue view keeps its own tenant/action scope and status set; these filters only
narrow inside it. `status` must be one of the view's own `queue_statuses`, so a filter can
never widen a queue into another queue's rows. Dates are the makerspace's local days.
"""

from datetime import date

from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError
from rest_framework.filters import BaseFilterBackend

from apps.core.ascii_int import ascii_int
from apps.hardware_requests.models import HardwareRequestItem
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES

OPEN_LOAN_STATUSES = ACTIVE_LOAN_STATUSES


def _positive_int(params, name):
    raw = params.get(name, "").strip()
    if not raw:
        return None
    value = ascii_int(raw)
    if value is None:
        raise ValidationError({name: gettext("Enter a whole number.")})
    return value


def _local_date(params, name):
    raw = params.get(name, "").strip()
    if not raw:
        return None
    try:
        day = date.fromisoformat(raw)
        if day.isoformat() != raw:
            raise ValueError
        return day
    except ValueError as exc:
        raise ValidationError({name: gettext("Use the YYYY-MM-DD date format.")}) from exc


class RequestQueueFilter(BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        params = request.query_params
        allowed = tuple(getattr(view, "queue_statuses", ()))
        status = params.get("status", "").strip()
        if status:
            if status not in allowed:
                raise ValidationError({"status": gettext("Unsupported filter value.")})
            queryset = queryset.filter(status=status)
        product = _positive_int(params, "product")
        if product is not None:
            queryset = queryset.filter(pk__in=HardwareRequestItem.objects.filter(product_id=product).values("request_id"))
        queryset = self._created_range(queryset, params, view)
        if set(allowed) & set(OPEN_LOAN_STATUSES):
            queryset = self._due(queryset, params, view)
        elif params.get("overdue") or params.get("due"):
            raise ValidationError({"overdue": gettext("This queue has no return deadline.")})
        return queryset

    def _created_range(self, queryset, params, view):
        after, before = _local_date(params, "created_after"), _local_date(params, "created_before")
        if after is None and before is None:
            return queryset
        if after and before and after > before:
            raise ValidationError({"created_before": gettext("The end date is before the start date.")})
        from apps.makerspaces.local_time import local_day_bounds
        from apps.makerspaces.models import Makerspace

        space = Makerspace.objects.get(pk=view.kwargs["makerspace_id"])
        for day, field, lookup, boundary in (
            (after, "created_after", "created_at__gte", 0),
            (before, "created_before", "created_at__lt", 1),
        ):
            if day is None:
                continue
            try:
                timestamp = local_day_bounds(space, day)[boundary]
            except OverflowError as exc:
                raise ValidationError({field: gettext("Enter a valid date.")}) from exc
            queryset = queryset.filter(**{lookup: timestamp})
        return queryset

    def _due(self, queryset, params, view):
        overdue = params.get("overdue", "").strip()
        if overdue not in ("", "true", "false"):
            raise ValidationError({"overdue": gettext("Unsupported filter value.")})
        if overdue == "true":
            queryset = queryset.filter(return_due_at__lt=timezone.now())
        due = params.get("due", "").strip()
        if due:
            from apps.operations.ledger_due_window import due_window

            window = due_window(view.kwargs["makerspace_id"], due)
            if window is None:
                raise ValidationError({"due": gettext("Unsupported filter value.")})
            queryset = queryset.filter(return_due_at__gte=window[0], return_due_at__lt=window[1])
        return queryset

    def get_schema_operation_parameters(self, view):
        statuses = list(getattr(view, "queue_statuses", ()))
        parameters = [
            {"name": "status", "in": "query", "required": False,
             "description": "Narrow to one status within this queue.",
             "schema": {"type": "string", "enum": statuses}},
            {"name": "product", "in": "query", "required": False,
             "description": "Only requests that include this inventory product id.",
             "schema": {"type": "integer", "minimum": 1}},
            {"name": "created_after", "in": "query", "required": False,
             "description": "Requested on or after this local date (YYYY-MM-DD).",
             "schema": {"type": "string", "format": "date"}},
            {"name": "created_before", "in": "query", "required": False,
             "description": "Requested on or before this local date (YYYY-MM-DD).",
             "schema": {"type": "string", "format": "date"}},
        ]
        if set(statuses) & set(OPEN_LOAN_STATUSES):
            parameters += [
                {"name": "overdue", "in": "query", "required": False,
                 "description": "`true` keeps only loans past their return deadline.",
                 "schema": {"type": "string", "enum": ["true", "false"]}},
                {"name": "due", "in": "query", "required": False,
                 "description": "Loans due back `today` (rest of the local day) or `soon` (the next few days).",
                 "schema": {"type": "string", "enum": ["today", "soon"]}},
            ]
        return parameters
