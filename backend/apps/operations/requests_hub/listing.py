"""DEEP-UX-5: one paginated, filterable list across every Requests-hub source.

Why a server-side merge rather than N client calls: a page of "oldest first across every type" is only correct
when one place sees every type's ordering. Each source is fetched only down to `offset + page size` rows of its
own ordering, merged, then sliced -- so a page costs at most (types x that many) narrow rows, and the page number
is capped so the cost stays bounded. Counts are exact `COUNT(*)`s on the same filtered querysets.

A source that fails is logged and named in `errors` (never a silent 0), like the dashboard counters (U13).
"""

from apps.core.ascii_int import ascii_int
import logging
from datetime import date, datetime, time, timedelta, timezone as dt_timezone

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.makerspaces.colleague_names import Colleagues

logger = logging.getLogger(__name__)
PAGE_SIZE = 24
MAX_PAGE = 40
ORDERINGS = ("created_at", "-created_at", "due_at")
ASSIGNED = ("me", "unassigned", "assigned")
REQUESTER_SEARCH = ("display_name", "first_name", "last_name", "username")


class HubParams:
    """Validated query parameters. Unknown values fall back to the default rather than erroring."""

    def __init__(self, data, available_keys):
        types = [value for value in (data.get("type") or "").split(",") if value in available_keys]
        self.types = types or list(available_keys)
        self.status = (data.get("status") or "").strip()[:40]
        self.q = (data.get("q") or "").strip()[:100]
        self.search_requester_names = True
        self.requester = _positive_int(data.get("requester"))
        self.assigned = data.get("assigned") if data.get("assigned") in ASSIGNED else ""
        self.overdue = data.get("overdue") in ("1", "true")
        self.created_after = _date(data.get("created_after"))
        self.created_before = _date(data.get("created_before"))
        self.ordering = data.get("ordering") if data.get("ordering") in ORDERINGS else "created_at"
        self.page = min(_positive_int(data.get("page")) or 1, MAX_PAGE)
        self.counts_only = data.get("view") == "counts"
        self.today = None  # the space's local date, set by `build_hub`

    def without(self, name):
        """A copy with one filter cleared (used after a source applied that filter itself)."""
        clone = object.__new__(HubParams)
        clone.__dict__.update(self.__dict__, **{name: ""})
        return clone


def _positive_int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 < number < 2**31 else None


def _date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _requester_match(source, lookup, value):
    match = Q(**{f"{source.requester}{lookup}": value})
    if source.requester_fallback:
        match |= Q(**{f"{source.requester}__isnull": True,
                      f"{source.requester_fallback}{lookup}": value})
    return match


def filtered(source, queryset, params, actor, now, nameable=Q()):
    """Apply the hub filters through the source's declared ORM paths. Never widens the scoped queryset.

    `nameable`: the rows whose requester the reader may know; a filter by person finds no others.
    """
    if params.status:
        queryset = queryset.filter(**{source.status_field: params.status})
    if params.created_after:
        queryset = queryset.filter(**{f"{source.created}__gte": params.created_after})
    if params.created_before:
        queryset = queryset.filter(**{f"{source.created}__lt": params.created_before})
    if params.requester:
        if not source.requester:
            return queryset.none()
        queryset = queryset.filter(_requester_match(source, "_id", params.requester) & nameable)
    if params.assigned:
        if not source.assignee:  # a type with no assignment concept matches no assignment filter
            return queryset.none()
        if source.assign_filter:
            return filtered(source, source.assign_filter(queryset, params.assigned, actor), params.without("assigned"),
                            actor, now, nameable)
        field = f"{source.assignee}_id"
        queryset = {"me": lambda qs: qs.filter(**{field: actor.pk}),
                    "unassigned": lambda qs: qs.filter(**{f"{field}__isnull": True}),
                    "assigned": lambda qs: qs.filter(**{f"{field}__isnull": False})}[params.assigned](queryset)
    if params.overdue:
        if not source.due:
            return queryset.none()
        queryset = queryset.filter(**{f"{source.due}__lt": params.today if source.due_is_date else now})
    if params.q:
        match = Q()
        for path in source.search:
            match |= Q(**{f"{path}__icontains": params.q})
        if source.requester and params.search_requester_names:
            for path in REQUESTER_SEARCH:
                match |= _requester_match(source, f"__{path}__icontains", params.q) & nameable
        search_id = ascii_int(params.q)
        if search_id is not None and queryset.model._meta.pk.get_internal_type() in ("AutoField", "BigAutoField"):
            match |= Q(pk=search_id)
        queryset = queryset.filter(match).distinct() if match else queryset.none()
    return queryset


def _order(source, ordering):
    if ordering == "due_at" and source.due:
        return (f"{source.due}", "pk")
    if ordering == "-created_at":
        return (f"-{source.created}", "-pk")
    return (source.created, "pk")


def _sort_key(row, ordering):
    def instant(value):
        if value is None:
            return datetime.max.replace(tzinfo=dt_timezone.utc)
        if isinstance(value, datetime):
            return value
        return datetime.combine(value, time.min, tzinfo=dt_timezone.utc)
    # Ids are text (a UUID for payouts); integer ids compare numerically so "10" follows "9".
    row_id = ascii_int(row["id"])
    ident = (row_id, "") if row_id is not None else (0, row["id"])
    if ordering == "due_at":
        return (instant(row["due_at"]), instant(row["created_at"]), row["type"], ident)
    return (instant(row["created_at"]), row["type"], ident)


def _mask(row, title_is_pii):
    from apps.accounts.pii_presentation import MASK

    for key in ("requester", "assignee"):
        if row[key]:
            row[key]["name"] = MASK
    if title_is_pii and row["title"]:
        row["title"] = MASK
    return row


def build_hub(actor, space, sources, data, *, now=None):
    """`{count, page, page_size, results, types, total, errors}` for one actor in one space."""
    from apps.accounts.pii_presentation import pii_visible

    from apps.makerspaces.local_time import local_wall_to_utc, to_local

    now = now or timezone.now()
    params = HubParams(data, [source.key for source in sources])
    if params.created_after and params.created_after != date.min:
        params.created_after = local_wall_to_utc(space, datetime.combine(params.created_after, time.min))
    else:
        params.created_after = None
    if params.created_before and params.created_before != date.max:
        next_day = params.created_before + timedelta(days=1)
        params.created_before = local_wall_to_utc(space, datetime.combine(next_day, time.min))
    else:
        params.created_before = None
    params.today = to_local(space, now).date()  # day-granular deadlines are judged on the space's local calendar
    # A platform superadmin without an open PII window sees masked names, and may not search by them either
    # (a name search would answer "is this person here?" through the count).
    masked = not pii_visible(actor, space.pk)
    if masked:
        params.q = params.q if ascii_int(params.q) is not None else ""
        params.search_requester_names = False
    offset = (params.page - 1) * PAGE_SIZE
    types, rows, errors, count = [], [], [], 0
    for source in sources:
        found = []
        try:
            # A savepoint per type: a database error in one source must not abort the request's transaction.
            with transaction.atomic():
                pending, matching = _collect(source, actor, space, params, offset, now, masked, found)
        except Exception as exc:  # one failing type must not blank the whole hub
            logger.error("Requests hub source failed", extra={"makerspace_id": space.pk, "type": source.key,
                                                             "error_type": type(exc).__name__}, exc_info=True)
            errors.append(source.key)
            continue
        if source.key in params.types:
            count += matching
            rows += found
        types.append({"key": source.key, "area": source.area, "pending": pending, "matching": matching,
                      "statuses": list(source.statuses), "has_assignee": bool(source.assignee),
                      "has_due": bool(source.due)})
    rows.sort(key=lambda row: _sort_key(row, params.ordering), reverse=params.ordering == "-created_at")
    return {"count": count, "page": params.page, "page_size": PAGE_SIZE,
            "results": rows[offset:offset + PAGE_SIZE], "types": types,
            "total": sum(row["pending"] for row in types), "errors": errors}


def _collect(source, actor, space, params, offset, now, masked, found):
    """Counts for one type, appending its first `offset + page size` rows (when listed) to `found`."""
    base = source.queryset(actor, space, now)
    pending = base.count()
    known = Colleagues(actor, space.pk, source.staff_requester, members_named=source.member_requester) \
        if source.staff_requester else None
    nameable = known.q(f"{source.requester}_id") if known and source.requester else Q()
    queryset = filtered(source, base, params, actor, now, nameable)
    matching = queryset.count()
    if source.key in params.types and not params.counts_only and matching:
        window = queryset.order_by(*_order(source, params.ordering))[:offset + PAGE_SIZE]
        # `quick_for` narrows the verbs to what this actor holds: a tuple, or a per-row callable.
        allowed = source.quick_for(actor, space) if source.quick_for else source.quick
        for obj in window:
            row = source.project(obj, now)
            if known and row["requester"] and row["requester"] != row["assignee"] \
                    and not known.knows(row["requester"]["id"]):  # whoever the job is assigned to stays named (2344)
                row["requester"] = {"id": None, "name": gettext("A colleague")}
            if source.due_is_date and row["due_at"]:
                row["overdue"] = row["due_at"] < params.today
            verbs = allowed(obj) if callable(allowed) else allowed
            row["quick_actions"] = [verb for verb in row["quick_actions"] if verb in verbs]
            found.append(_mask(row, source.title_is_pii) if masked else row)
    return pending, matching


__all__ = ["build_hub", "PAGE_SIZE", "MAX_PAGE", "ORDERINGS", "ASSIGNED"]
