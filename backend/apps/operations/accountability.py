from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.pii_presentation import mask_data, pii_visible
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import (
    HardwareRequest,
    PublicProblemReport,
    PublicToolLoan,
    RequesterAccountability,
)
from apps.makerspaces.anonymous_requesters import anonymous_requester_ids
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.member_unit_scope import allowed_user_ids, narrow_user_queryset
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.operations.report_member_scope import scope_meta


def _anonymous_accountability(makerspace_id, principals, people):
    """Damage and loss recorded against account-less requests, as one total.

    Not a ranking row and deliberately not shaped like one: there is no person to name,
    contact or restrict here, only a count of what strangers did not bring back.
    """
    totals = people(RequesterAccountability.objects.filter(
        makerspace_id=makerspace_id, requester_id__in=principals
    ), "requester_id").aggregate(
        damaged=Count("id", filter=Q(issue_type=RequesterAccountability.IssueType.DAMAGED)),
        missing=Count("id", filter=Q(issue_type=RequesterAccountability.IssueType.MISSING)),
        total_issues=Count("id"),
        total_quantity=Coalesce(Sum("quantity"), 0),
    )
    return {key: value or 0 for key, value in totals.items()}


def accountability_data(makerspace_id, *, limit=200, viewer=None, action=rbac.Action.MANAGE_MEMBERS):
    """Decision 2199: the people lists and totals are the viewer's unit; overdue and problem rows stay area lists."""
    def people(queryset, lookup):
        if viewer is None:
            return queryset
        return narrow_user_queryset(queryset, viewer, makerspace_id, lookup, action)

    principals = anonymous_requester_ids([makerspace_id])
    repeat_offenders, repeat_truncated = _repeat_offenders(makerspace_id, limit, principals, people)
    overdue, overdue_truncated = _overdue_loans(makerspace_id, limit)
    problem_reports, problems_truncated = _problem_reports(makerspace_id, limit)
    restrictions, restrictions_truncated = _restricted_requesters(makerspace_id, limit, people)
    _mask_unseen((*repeat_offenders, *restrictions), viewer, makerspace_id)
    data = {
        "repeat_offenders": repeat_offenders,
        # The damage and loss that the excluded principal was carrying, kept as a total
        # rather than dropped: an accountability panel that silently lost every
        # account-less incident would be worse than one that named a fictional person.
        "anonymous_accountability": _anonymous_accountability(makerspace_id, principals, people),
        "overdue": overdue,
        "restrictions": restrictions,
        "problem_reports": problem_reports,
        "truncated": {
            "repeat_offenders": repeat_truncated,
            "overdue": overdue_truncated,
            "problem_reports": problems_truncated,
            "restrictions": restrictions_truncated,
        },
    }
    if viewer is not None and allowed_user_ids(viewer, makerspace_id, action) is not None:
        data["meta"] = scope_meta(True)
    return data


def _mask_unseen(rows, viewer, makerspace_id):
    """Hide people from a superadmin without a PII window; `username` is not a key the response net knows."""
    if viewer is None:
        return
    for row in rows:
        if not pii_visible(viewer, makerspace_id, subject=row["requester_id"]):
            mask_data(row, ("username", "restriction_reason"))


def inventory_read_view(makerspace_id, *, limit=200, viewer=None):
    """Decision 248 / IN8: the same overdue and repeat-damage rows for the Inventory Manager, read-only.

    Restricted accounts and the reason text are the people page's (manage_members), so they are left out;
    problem reports have their own inventory queue.
    """
    data = accountability_data(makerspace_id, limit=limit, viewer=viewer, action=rbac.Action.VIEW_INVENTORY)
    data["restrictions"], data["problem_reports"] = [], []
    data["truncated"]["problem_reports"] = False
    data["truncated"]["restrictions"] = False
    for row in data["repeat_offenders"]:
        row.pop("restriction_reason", None)
        row.pop("membership_id", None)
    return data


def open_problem_reports_queryset(makerspace_id):
    """Unresolved problem reports, oldest first (``pk`` breaks ties so page boundaries are stable)."""
    return (
        PublicProblemReport.objects.filter(makerspace_id=makerspace_id, resolved_at__isnull=True)
        .select_related("requester", "loan", "request").prefetch_related("request__items__product")
        .order_by("created_at", "pk")
    )


def problem_report_row(report):
    return {
        "id": report.id,
        "requester_username": report.requester.username,
        "label": report.loan.target_label,
        "note": report.note,
        "created_at": report.created_at.isoformat(),
        "items": [
            {
                "id": item.id,
                "product_name": item.product.name,
                "issued_quantity": item.issued_quantity,
                "tracking_mode": item.product.tracking_mode,
            }
            for item in report.request.items.all()
        ],
    }


def _problem_reports(makerspace_id, limit):
    rows = list(open_problem_reports_queryset(makerspace_id)[: limit + 1])
    return [problem_report_row(report) for report in rows[:limit]], len(rows) > limit


def _repeat_offenders(makerspace_id, limit, principals, people):
    rows = list(
        # Excluded BEFORE the limit, not after: filtering a materialized page would let
        # the principal push a real repeat offender off the end of the list.
        people(RequesterAccountability.objects.filter(makerspace_id=makerspace_id), "requester_id")
        .exclude(requester_id__in=principals)
        .values(
            "requester_id",
            "requester__username",
            "requester__access_status",
            "requester__restriction_reason",
        )
        .annotate(
            damaged=Count("id", filter=Q(issue_type=RequesterAccountability.IssueType.DAMAGED)),
            missing=Count("id", filter=Q(issue_type=RequesterAccountability.IssueType.MISSING)),
            total_issues=Count("id"),
            total_quantity=Coalesce(Sum("quantity"), 0),
        )
        .order_by("-total_issues", "-total_quantity", "requester_id")[: limit + 1]
    )
    # Decision 2124: the row offers to pause this person's membership of this space.
    memberships = dict(MakerspaceMembership.objects.filter(
        makerspace_id=makerspace_id, status="active", user_id__in=[row["requester_id"] for row in rows],
    ).values_list("user_id", "pk"))
    return [
        {
            "requester_id": row["requester_id"],
            "membership_id": memberships.get(row["requester_id"]),
            "username": row["requester__username"],
            "access_status": row["requester__access_status"],
            "restriction_reason": row["requester__restriction_reason"],
            "damaged": row["damaged"],
            "missing": row["missing"],
            "total_issues": row["total_issues"],
            "total_quantity": row["total_quantity"],
        }
        for row in rows[:limit]
    ], len(rows) > limit


def _overdue_loans(makerspace_id, limit):
    now = timezone.now()
    # Bound each source at the DB (limit + 1, oldest first) before materializing so a
    # makerspace with thousands of overdue loans can't load them all into memory.
    rows = _overdue_requests(makerspace_id, now, limit) + _overdue_direct_loans(makerspace_id, now, limit)
    rows.sort(key=lambda row: row["due_at"])
    truncated = len(rows) > limit
    return [
        {
            **row,
            "due_at": row["due_at"].isoformat(),
            "days_overdue": (now - row["due_at"]).days,
        }
        for row in rows[:limit]
    ], truncated


def _overdue_requests(makerspace_id, now, limit):
    queryset = (
        HardwareRequest.objects.filter(
            makerspace_id=makerspace_id,
            status__in=list(ACTIVE_LOAN_STATUSES),
            return_due_at__lt=now,
            public_tool_loan__isnull=True,
        )
        .select_related("requester")
        .prefetch_related("items__product")
        .order_by("return_due_at")[: limit + 1]
    )
    principals = set(anonymous_requester_ids([makerspace_id]))
    return [
        {
            "type": "request",
            "reference_id": request.id,
            # `requester_label` prefers the request's own contact snapshot, so an
            # account-less overdue loan shows the email the borrower actually gave
            # instead of the principal's internal `member_<uuid>` username.
            "requester_username": requester_label(request),
            # DEEP-UX-3: the member 360 link; None for the shared account-less principal (no one person).
            "requester_id": None if request.requester_id in principals else request.requester_id,
            "label": _request_label(request),
            "due_at": request.return_due_at,
        }
        for request in queryset
    ]


def _overdue_direct_loans(makerspace_id, now, limit):
    queryset = PublicToolLoan.objects.filter(
        makerspace_id=makerspace_id,
        status=PublicToolLoan.Status.CHECKED_OUT,
        due_at__lt=now,
    ).select_related("requester").order_by("due_at")[: limit + 1]
    principals = set(anonymous_requester_ids([makerspace_id]))
    return [
        {
            "type": "direct",
            "reference_id": loan.id,
            "requester_username": loan.requester.username,
            "requester_id": None if loan.requester_id in principals else loan.requester_id,
            "label": loan.target_label,
            "due_at": loan.due_at,
        }
        for loan in queryset
    ]


def _request_label(request):
    names = [item.product.name for item in request.items.all()]
    label = ", ".join(names[:5])
    if len(names) > 5:
        label = f"{label}, ..."
    return label


def _restricted_requesters(makerspace_id, limit, people):
    # The principal can never legitimately appear here -- restrict/restore both refuse it
    # via `refuse_anonymous_requester_access_mutation` -- but it is excluded anyway, so a
    # row created before that guard, or by a direct DB edit, cannot render as a person.
    principals = anonymous_requester_ids([makerspace_id])
    rows = list(
        people(User.objects.all(), "pk").exclude(pk__in=principals).filter(
            accountability_records__makerspace_id=makerspace_id,
            access_status__in=[
                User.AccessStatus.RESTRICTED,
                User.AccessStatus.SUSPENDED,
            ],
        )
        .distinct()
        .order_by("username", "pk")[: limit + 1]
    )
    return [{
        "requester_id": user.pk,
        "username": user.username,
        "access_status": user.access_status,
        "restriction_reason": user.restriction_reason,
    } for user in rows[:limit]], len(rows) > limit
