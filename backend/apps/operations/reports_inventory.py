from django.db.models import Count, Sum

from apps.accounts import rbac
from apps.boxes.models import QrScanEvent
from apps.makerspaces.anonymous_requesters import anonymous_requester_ids
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.hardware_requests.display import label_from_candidates, requester_label
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_registry import module_available
from apps.makerspaces.platform import module_enabled
from apps.operations.report_scope import eligible_makerspace_ids
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


def build_summary(makerspace_id, *, limit=None, date_range=None):
    return _summary(makerspace_id)


def build_taken_items(makerspace_id, *, limit=None, date_range=None):
    return _taken_items(makerspace_id, makerspace_id is None, limit, date_range)


def build_active_loans(makerspace_id, *, limit=None, date_range=None, actor=None):
    return _active_loans(makerspace_id, makerspace_id is None, limit, date_range, actor)


def build_returns(makerspace_id, *, limit=None, date_range=None, actor=None):
    return _returns(makerspace_id, makerspace_id is None, limit, date_range, actor)


def build_damaged_missing(makerspace_id, *, limit=None, date_range=None):
    return _damaged_missing(makerspace_id, makerspace_id is None, limit)


def build_damaged_lost(makerspace_id, *, limit=None, date_range=None):
    return _damaged_lost(makerspace_id, makerspace_id is None, limit)


def build_qr_scans(makerspace_id, *, limit=None, date_range=None):
    return _qr_scans(makerspace_id, makerspace_id is None, limit, date_range)


def build_most_lent(makerspace_id, *, limit=None, date_range=None):
    return _most_lent(makerspace_id, makerspace_id is None, limit, date_range)


def build_top_borrowers(makerspace_id, *, limit=None, date_range=None, actor=None):
    return _top_borrowers(makerspace_id, makerspace_id is None, limit, date_range, actor)


def build_recently_added(makerspace_id, *, limit=None, date_range=None):
    return _recently_added(makerspace_id, makerspace_id is None, limit, date_range)


def _limit_queryset(qs, limit):
    return qs if limit is None else qs[:limit]


def _summary(makerspace_id):
    products = _products(makerspace_id)
    assets = _assets(makerspace_id)
    requests = _requests(makerspace_id)
    return {
        "products": products.count(),
        "assets": assets.count(),
        "active_loans": requests.filter(
            status__in=list(ACTIVE_LOAN_STATUSES)
        ).count(),
        "available_quantity": products.aggregate(total=Sum("available_quantity"))["total"] or 0,
        "issued_quantity": products.aggregate(total=Sum("issued_quantity"))["total"] or 0,
        "damaged_quantity": products.aggregate(total=Sum("damaged_quantity"))["total"] or 0,
        "missing_quantity": products.aggregate(total=Sum("lost_quantity"))["total"] or 0,
    }


def _taken_items(makerspace_id, aggregate, limit=None, date_range=None):
    # Group by product_id (not name) so two distinct products sharing a name are not
    # merged - there is no unique (makerspace, name) constraint. Name stays the display column.
    group = ["product_id", "product__name"]
    display = ["product__name"]
    header = ["product", "issued_quantity"]
    if aggregate:
        group = ["request__makerspace_id", *group]
        display = ["request__makerspace_id", *display]
        header = ["makerspace_id", *header]
    qs = (_apply_date_range(_items(makerspace_id), "request__issued_at", date_range)
          .filter(issued_quantity__gt=0).values(*group).annotate(quantity=Sum("issued_quantity"))
          .order_by("-quantity"))
    qs = _limit_queryset(qs, limit)
    return [header, *[[_value(row, key) for key in display] + [row["quantity"] or 0] for row in qs]]


def _in_unit(qs, actor, makerspace_id, lookup):
    """Decision 2204: borrowers are narrowed before grouping and before the limit."""
    if makerspace_id is None:
        return qs
    return narrow_user_queryset(qs, actor, makerspace_id, lookup, rbac.Action.VIEW_AUDIT)


def _active_loans(makerspace_id, aggregate, limit=None, date_range=None, actor=None):
    header = ["id", "requester", "status", "issued_at", "count"]
    if aggregate:
        header = ["makerspace_id", *header]
    qs = _apply_date_range(_requests(makerspace_id), "issued_at", date_range).select_related("requester").filter(
        status__in=list(ACTIVE_LOAN_STATUSES)
    ).order_by("-issued_at")
    qs = _limit_queryset(_in_unit(qs, actor, makerspace_id, "requester_id"), limit)
    return [header, *[_request_row(request, aggregate, request.issued_at) for request in qs]]


def _returns(makerspace_id, aggregate, limit=None, date_range=None, actor=None):
    header = ["id", "requester", "status", "closed_at", "count"]
    if aggregate:
        header = ["makerspace_id", *header]
    qs = _apply_date_range(_requests(makerspace_id), "closed_at", date_range).select_related("requester").filter(
        status__in=[HardwareRequest.Status.RETURNED, HardwareRequest.Status.CLOSED_WITH_ISSUE]
    ).order_by("-closed_at")
    qs = _limit_queryset(_in_unit(qs, actor, makerspace_id, "requester_id"), limit)
    return [header, *[_request_row(request, aggregate, request.closed_at) for request in qs]]


def _request_row(request, aggregate, timestamp):
    # Readable holder label (never the internal checkin_<hash>); matches the ledger.
    prefix = [request.makerspace_id] if aggregate else []
    return [*prefix, request.id, requester_label(request), request.status, timestamp, 1]


def _damaged_missing(makerspace_id, aggregate, limit=None):
    values = ["name", "damaged_quantity", "lost_quantity"]
    header = ["product", "damaged_quantity", "missing_quantity"]
    return _product_quantity_rows(makerspace_id, aggregate, values, header, limit)


def _damaged_lost(makerspace_id, aggregate, limit=None):
    values = ["name", "damaged_quantity", "lost_quantity"]
    header = ["product_name", "damaged_quantity", "lost_quantity"]
    return _product_quantity_rows(makerspace_id, aggregate, values, header, limit)


def _qr_scans(makerspace_id, aggregate, limit=None, date_range=None):
    values = ["context"]
    header = ["context", "count"]
    if aggregate:
        values = ["makerspace_id", *values]
        header = ["makerspace_id", *header]
    qs = _apply_date_range(_qr_events(makerspace_id), "created_at", date_range).values(*values).annotate(count=Count("id")).order_by(*values)
    qs = _limit_queryset(qs, limit)
    return [header, *[[_value(row, key) for key in values] + [row["count"]] for row in qs]]


def _most_lent(makerspace_id, aggregate, limit=None, date_range=None):
    # Group by product_id (not name) so distinct products sharing a name keep separate
    # lend counts; name remains the display column.
    group = ["product_id", "product__name"]
    display = ["product__name"]
    header = ["product_name", "times_lent", "total_quantity_lent"]
    if aggregate:
        group = ["request__makerspace_id", *group]
        display = ["request__makerspace_id", *display]
        header = ["makerspace_id", *header]
    qs = (
        _apply_date_range(_items(makerspace_id), "request__issued_at", date_range)
        .filter(issued_quantity__gt=0)
        .values(*group)
        .annotate(
            times_lent=Count("request_id", distinct=True),
            total_quantity_lent=Sum("issued_quantity"),
        )
        .order_by("-times_lent", "-total_quantity_lent", "product__name")
    )
    qs = _limit_queryset(qs, limit)
    return [
        header,
        *[
            [_value(row, key) for key in display]
            + [row["times_lent"], row["total_quantity_lent"] or 0]
            for row in qs
        ],
    ]


def _top_borrowers(makerspace_id, aggregate, limit=None, date_range=None, actor=None):
    # Group by stable requester id only; request-level display fields can vary over
    # time and must not fragment a single borrower's totals.
    values = ["request__requester_id"]
    header = ["holder", "requests", "items_borrowed"]
    if aggregate:
        values = ["request__makerspace_id", *values]
        header = ["makerspace_id", *header]
    qs = (
        _apply_date_range(_items(makerspace_id), "request__issued_at", date_range)
        .filter(issued_quantity__gt=0)
        # Every account-less request in a space shares ONE requester principal, so
        # without this they rank as a single fictional "top borrower". Excluded before
        # the grouping so the ranking and any limit are computed over real people only.
        .exclude(request__requester_id__in=anonymous_requester_ids())
        .values(*values)
        .annotate(
            requests=Count("request_id", distinct=True),
            items_borrowed=Sum("issued_quantity"),
        )
        .order_by(
            *(["request__makerspace_id"] if aggregate else []),
            "-requests",
            "-items_borrowed",
            "request__requester_id",
        )
    )
    ranked = list(_limit_queryset(_in_unit(qs, actor, makerspace_id, "request__requester_id"), limit))
    keys = {(row.get("request__makerspace_id"), row["request__requester_id"]) for row in ranked}
    group = ("makerspace_id", "requester_id") if aggregate else ("requester_id",)
    source = _requests(makerspace_id).filter(requester_id__in={requester for _, requester in keys}).order_by(
        *group, "-pk",
    ).distinct(*group).values_list("makerspace_id", "requester_id", "requester_username", "requester__username")
    labels = {(space_id if aggregate else None, requester_id): label_from_candidates(snapshot, username)
              for space_id, requester_id, snapshot, username in source}
    rows = []
    for row in ranked:
        holder = labels.get((row.get("request__makerspace_id") if aggregate else None, row["request__requester_id"]), "Member")
        prefix = [row["request__makerspace_id"]] if aggregate else []
        rows.append([*prefix, holder, row["requests"], row["items_borrowed"] or 0])
    return [header, *rows]


def _recently_added(makerspace_id, aggregate, limit=None, date_range=None):
    values = ["name", "created_at", "total_quantity"]
    header = ["product_name", "created_at", "total_quantity"]
    if aggregate:
        values = ["makerspace_id", *values]
        header = ["makerspace_id", *header]
    qs = _apply_date_range(_products(makerspace_id), "created_at", date_range).order_by("-created_at", "-id")
    qs = _limit_queryset(qs, limit)
    return [header, *[[_value(product, key) for key in values] for product in qs]]


def _product_quantity_rows(makerspace_id, aggregate, values, header, limit=None):
    if aggregate:
        values = ["makerspace_id", *values]
        header = ["makerspace_id", *header]
    qs = _products(makerspace_id).order_by("name")
    qs = _limit_queryset(qs, limit)
    return [header, *[[_value(product, key) for key in values] for product in qs]]


def _products(makerspace_id):
    qs = InventoryProduct.objects.filter(is_archived=False)
    if makerspace_id is None:
        return qs.filter(makerspace_id__in=eligible_makerspace_ids())
    return qs.filter(makerspace_id=makerspace_id)


def _assets(makerspace_id):
    qs = InventoryAsset.objects.filter(product__is_archived=False).exclude(status=InventoryAsset.Status.RETIRED)
    if makerspace_id is None:
        ids = eligible_makerspace_ids("asset_units") if module_available("asset_units") else []
        return qs.filter(makerspace_id__in=ids)
    makerspace = Makerspace.objects.filter(id=makerspace_id).first()
    if makerspace is None or not module_enabled(makerspace, "asset_units"):
        return qs.none()
    return qs.filter(makerspace_id=makerspace_id)


def _items(makerspace_id):
    qs = HardwareRequestItem.objects.select_related("request", "product").filter(product__is_archived=False)
    if makerspace_id is None:
        return qs.filter(request__makerspace_id__in=eligible_makerspace_ids())
    return qs.filter(request__makerspace_id=makerspace_id)


def _requests(makerspace_id):
    qs = HardwareRequest.objects.all()
    if makerspace_id is None:
        return qs.filter(makerspace_id__in=eligible_makerspace_ids())
    return qs.filter(makerspace_id=makerspace_id)


def _qr_events(makerspace_id):
    qs = QrScanEvent.objects.all()
    if makerspace_id is None:
        return qs.filter(makerspace_id__in=eligible_makerspace_ids())
    return qs.filter(makerspace_id=makerspace_id)


def _apply_date_range(qs, field, date_range):
    if not date_range:
        return qs
    start, end = date_range
    if start is not None:
        qs = qs.filter(**{f"{field}__gte": start})
    if end is not None:
        qs = qs.filter(**{f"{field}__lt": end})
    return qs


def _value(source, key):
    return source[key] if isinstance(source, dict) else getattr(source, key)
