"""DEEP-UX-6: loan due-back dates as a Schedule layer (`loans`).

The staff Schedule (decision 242(k)) showed bookings, events, shifts, machine jobs and maintenance but not
when borrowed hardware is due back, so the lending side of a Space Manager's week lived only on the
Ledger. This module adds that layer without editing `schedule.py` (its operations are pinned by the D04
census): the route merges these entries into the `build_schedule` payload.

Who sees it mirrors the dashboard's due-back counters (`dashboard_attention.lending`): lending switched on
(`loans.enabled`) and RETURN_REQUEST or VIEW_INVENTORY held here. Rows go through
`rbac.scope_by_makerspace`, and a direct or self-checkout loan (a workflow request AND a tool-loan row) is
listed once, by the tool loan's own due time, exactly as `dashboard_due_back` counts it.
"""

from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled
from apps.operations.schedule import LAYERS, MAX_ENTRIES, build_schedule, entry, parse_window
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES

LOANS = "loans"
ALL_LAYERS = (*LAYERS, LOANS)
OPEN_STATUSES = ACTIVE_LOAN_STATUSES


def loans_available(actor, space):
    return feature_enabled(space, "loans.enabled") and (
        rbac.can(actor, rbac.Action.RETURN_REQUEST, space.pk) or rbac.can(actor, rbac.Action.VIEW_INVENTORY, space.pk))


def _label(request):
    """`(title, ledger search)`: the first item's name finds the loan on the Ledger."""
    names = [item.product.name for item in request.items.all()]
    if not names:
        return gettext("Loan #{id}").format(id=request.pk), ""
    return (names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1}"), names[0]


def loan_rows(actor, space, low, high, now):
    """One entry per open loan whose due-back time falls in `[low, high)`; past due reads `overdue`."""
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan

    direct = rbac.scope_by_makerspace(actor, PublicToolLoan.objects.filter(makerspace=space, returned_at__isnull=True))
    requests = rbac.scope_by_makerspace(actor, HardwareRequest.objects.filter(
        makerspace=space, status__in=OPEN_STATUSES, return_due_at__gte=low, return_due_at__lt=high,
    )).exclude(pk__in=direct.values("request_id")).prefetch_related("items__product")
    rows = [(request.return_due_at, request.pk, *_label(request)) for request in requests.order_by("return_due_at", "pk")[:MAX_ENTRIES]]
    rows += [(loan.due_at, loan.request_id, loan.target_label, loan.target_label)
             for loan in direct.filter(due_at__gte=low, due_at__lt=high).order_by("due_at", "request_id")[:MAX_ENTRIES]]
    return [entry(LOANS, "lending", request_id, gettext("Due back: {label}").format(label=label), due, due,
                  "overdue" if due < now else "due", "ledger", **({"q": search} if search else {}))
            for due, request_id, label, search in sorted(rows, key=lambda row: (row[0], row[1]))]


def build_schedule_with_loans(actor, space, *, start=None, end=None, layers=None, now=None):
    """`build_schedule` plus the `loans` layer, re-sorted, re-capped and re-grouped as one payload."""
    now = now or timezone.now()
    # A filter naming only `loans` must still pass build_schedule a non-empty list, or it returns every layer.
    others = [layer for layer in layers if layer != LOANS] or ["none"] if layers else None
    payload = build_schedule(actor, space, start=start, end=end, layers=others, now=now)
    if not loans_available(actor, space):
        return payload
    payload["layers"] = [*payload["layers"], LOANS]
    if layers and LOANS not in layers:
        return payload
    _first, _last, low, high = parse_window(space, start, end, now)
    rows = sorted(payload["entries"] + loan_rows(actor, space, low, high, now),
                  key=lambda row: (row["starts_at"], row["layer"], row["id"]))[:MAX_ENTRIES]
    groups = {}
    for row in rows:
        groups[row["area"]] = groups.get(row["area"], 0) + 1
    payload["entries"] = rows
    payload["groups"] = [{"area": area, "count": count} for area, count in sorted(groups.items())]
    return payload


__all__ = ["ALL_LAYERS", "LOANS", "build_schedule_with_loans", "loan_rows", "loans_available"]
