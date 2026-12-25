"""Requests-hub sources for the operational areas: bookings to approve, machine jobs to review / start / hand
over, repairs to triage or work, and stocktakes to approve.

Each type borrows the scope its own staff route uses: `booking_authority.spaces_for(manage_reservations)` (the
space's MANAGE_BOOKINGS plus resource grants), the machine partition of MANAGE_MACHINES and of
COLLECT_SERVICE_REQUEST, the repairs reach `authority.visible_issues`, and the stocktake approver rule.
"""

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.makerspaces.platform import feature_enabled, module_enabled

from .registry import Source, hub_row

A = rbac.Action


def _booking_spaces(actor, space):
    from apps.bookings import booking_authority
    from apps.bookings.booking_permissions import MANAGE_RESERVATIONS
    from apps.bookings.models import BookableSpace

    return booking_authority.spaces_for(actor, MANAGE_RESERVATIONS, BookableSpace.objects.filter(makerspace=space))


def _bookings(actor, space, now):
    from apps.bookings.models import Booking

    return Booking.objects.filter(space__in=_booking_spaces(actor, space), status="pending").select_related("space", "member")


BOOKING = Source(
    key="booking", area="bookings", statuses=("pending",),
    available=lambda actor, space: module_enabled(space, "bookings") and (
        rbac.can(actor, A.MANAGE_BOOKINGS, space.pk) or _booking_spaces(actor, space).exists()),
    queryset=_bookings, requester="member", due="starts_at", search=("space__name",),
    quick=("approve", "reject"), quick_statuses=("pending",),
    project=lambda row, now: hub_row(BOOKING, row, title=row.space.name, status=row.status, created_at=row.created_at,
                                     requester=row.member, due_at=row.starts_at, now=now, tab="bookings",
                                     filters={"space": row.space_id, "booking": row.pk, "bookingTab": "requests"},
                                     answers=row.custom_answers),
)


def _jobs_on(space):
    return module_enabled(space, "machines") and module_enabled(space, "machine_service")


def _jobs(actor, space, action, partition, statuses):
    from apps.machines.models import MachineServiceRequest

    rows = rbac.scope_by_action(actor, action, MachineServiceRequest.objects.filter(makerspace=space, status__in=statuses))
    scope = partition(actor, space.pk)
    rows = rows if scope is None else rows.filter(scope)
    # The job list's own requester narrowing (`views_machine_service_common._requester_scope`).
    return narrow_user_queryset(rows, actor, space.pk, "requester_id", "manage_machines").select_related(
        "member", "requester")


def _manage_jobs(actor, space, now):
    from apps.machines.service_request_partitions import machine_partition_q

    return _jobs(actor, space, A.MANAGE_MACHINES, machine_partition_q, ("pending", "accepted"))


def _collect_jobs(actor, space, now):
    from apps.machines.service_request_partitions import collect_partition_q

    return _jobs(actor, space, A.COLLECT_SERVICE_REQUEST, collect_partition_q, ("completed",))


def _job_row(source_ref):
    return lambda row, now: hub_row(
        source_ref(), row, title=row.title, status=row.status, created_at=row.created_at,
        requester=row.member or row.requester, due_at=row.needed_by, now=now, tab="machines",
        filters={"job": row.pk})


MACHINE_JOB = Source(
    key="machine_job", area="machines", statuses=("pending", "accepted"),
    available=lambda actor, space: _jobs_on(space) and rbac.can(actor, A.MANAGE_MACHINES, space.pk),
    queryset=_manage_jobs, requester="member", requester_fallback="requester",
    due="needed_by", due_is_date=True, search=("title",),
    project=_job_row(lambda: MACHINE_JOB),
)

JOB_COLLECTION = Source(
    key="job_collection", area="machines", statuses=("completed",),
    available=lambda actor, space: _jobs_on(space) and rbac.can(actor, A.COLLECT_SERVICE_REQUEST, space.pk),
    queryset=_collect_jobs, requester="member", requester_fallback="requester", search=("title",),
    project=_job_row(lambda: JOB_COLLECTION),
)


def _repairs_on(space):
    from apps.maintenance.repairs import areas

    return any(areas.area_on(space, area) for area in areas.AREAS)


def _repairs(actor, space, now):
    from apps.maintenance.models import IssueReport
    from apps.maintenance.repairs.authority import visible_issues

    return visible_issues(actor, space).filter(state__in=IssueReport.OPEN_STATES).select_related("reporter") \
        .prefetch_related("assignments__person")


def _repair_assignment(queryset, mode, actor):
    from apps.maintenance.repairs.authority import assigned_q

    if mode == "me":
        return queryset.filter(assigned_q(actor)).distinct()
    return queryset.filter(assignments__isnull=mode == "unassigned").distinct()


def _first_person(issue):
    return next((row.person for row in issue.assignments.all() if row.person_id), None)


REPAIR = Source(
    key="repair", area="repairs", statuses=("reported", "triaged", "assigned", "in_progress"), status_field="state",
    available=lambda actor, space: _repairs_on(space) and any(rbac.can(actor, action, space.pk) for action in (
        A.MANAGE_MACHINES, A.EDIT_INVENTORY, A.MANAGE_BOOKINGS, A.WORK_REPAIRS)),
    queryset=_repairs, requester="reporter", assignee="assignments__person", assign_filter=_repair_assignment,
    search=("title",), member_requester=True,
    staff_requester=(A.MANAGE_MACHINES, A.EDIT_INVENTORY, A.MANAGE_BOOKINGS, A.WORK_REPAIRS),
    project=lambda row, now: hub_row(REPAIR, row, title=row.title, status=row.state, created_at=row.created_at,
                                     requester=row.reporter, assignee=_first_person(row), now=now, tab="repairs",
                                     filters={"issue": row.pk}),
)


def _stocktakes(actor, space, now):
    from apps.operations.stocktake_discipline import approvable_stocktakes

    return approvable_stocktakes(actor, space).select_related("started_by")


STOCKTAKE = Source(
    key="stocktake", area="lending", statuses=("completed",), created="started_at",
    available=lambda actor, space: (module_enabled(space, "stocktake") and feature_enabled(space, "loans.enabled")
                                    and rbac.can(actor, A.EDIT_INVENTORY, space.pk)
                                    and rbac.can(actor, A.MANAGE_MAKERSPACE, space.pk)),
    queryset=_stocktakes, requester="started_by", staff_requester=(A.EDIT_INVENTORY,),
    project=lambda row, now: hub_row(STOCKTAKE, row, title="", status=row.status, created_at=row.started_at,
                                     requester=row.started_by, now=now, tab="stocktake", filters={"stocktake": row.pk}),
)

SOURCES = (BOOKING, MACHINE_JOB, JOB_COLLECTION, REPAIR, STOCKTAKE)
