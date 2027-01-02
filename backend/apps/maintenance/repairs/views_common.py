"""Shared lookups for the repairs routes: every row through rbac's makerspace scope first."""

from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse
from rest_framework.pagination import PageNumberPagination

from apps.accounts import rbac
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.models import Makerspace

from . import areas, authority

ERRORS = {code: OpenApiResponse(ErrorSerializer) for code in (400, 401, 403, 404, 409)}
TAGS = ["Repairs"]


class IssuePagination(PageNumberPagination):
    page_size = 24


def space_for(actor, makerspace_id):
    return get_object_or_404(rbac.scope_by_makerspace(actor, Makerspace.objects.all(), makerspace_field="pk"),
                             pk=makerspace_id)


def manageable_or_covered_machines(actor, space, action):
    from apps.machines.access import scope_manageable_machines_for_actor
    from apps.machines.models import Machine

    rows = rbac.scope_by_makerspace(actor, Machine.objects.filter(makerspace=space))
    managed = scope_manageable_machines_for_actor(actor, rows)
    if not rbac.can(actor, action, space.pk):
        return managed
    contact = authority.contact_for(actor, space.pk)
    type_ids, machine_ids = authority.membership_reach(actor, space.pk)
    if contact is not None:
        type_ids = type_ids.union(row.machine_type_id for row in contact.coverage.all() if row.kind == "machine_type")
    return rows.filter(
        Q(pk__in=managed.values("pk")) | Q(machine_type_id__in=type_ids) | Q(pk__in=machine_ids)
    )


def require_any(space, keys_by_area):
    if not areas.areas_on(space, keys_by_area):
        areas.refuse(" / ".join(keys_by_area.values()))


def require_issues(space):
    """The issue queue exists while any area has reporting or repairs switched on."""
    if not any(areas.area_on(space, area) for area in areas.AREAS):
        areas.refuse("repairs / issue reporting")


def issue_rows():
    from apps.maintenance.models import IssueAssignment, IssueReport
    return IssueReport.objects.select_related("makerspace", "machine", "product", "asset", "room").prefetch_related(
        Prefetch("assignments", queryset=IssueAssignment.objects.select_related("contact", "person")))


REPAIR_BASE_ACTIONS = (rbac.Action.MANAGE_MACHINES, rbac.Action.EDIT_INVENTORY, rbac.Action.MANAGE_BOOKINGS,
                       rbac.Action.WORK_REPAIRS, rbac.Action.RUN_MAINTENANCE)


def _require_area_live(row):
    """Mirror `visible_issues`' switch half: a row whose area (or repair job) is switched off is a plain 404 for
    everyone, so the 403 only ever answers a live surface (448, 673)."""
    from django.http import Http404
    live = areas.area_on(row.makerspace, row.area)
    if not live or (row.work_order_id is not None and not areas.on(row.makerspace, areas.REPAIRS[row.area])):
        raise Http404()


def issue_for(actor, pk):
    """An issue this actor may read; 404 with no standing in its space, 403 with staff standing and no repair action (593, 1069; a role holding one but out of reach is 404).

    A switched-off area answers a plain 404 first (448, 673).
    """
    from django.http import Http404

    from apps.admin_api.permissions import deny_local
    row = issue_rows().filter(pk=pk).first()
    if row is None:
        raise Http404()
    in_scope = rbac.scope_by_makerspace(actor, issue_rows()).filter(pk=pk).exists()
    if not (in_scope and authority.visible_issues(actor, row.makerspace).filter(pk=row.pk).exists()):
        def refuse(_space):
            _require_area_live(row)
            # Decision 1069: a role that HOLDS a repair base action but whose reach misses this issue is a 404;
            # only a role holding none of them is told 403.
            if any(rbac.can(actor, action, row.makerspace_id) for action in REPAIR_BASE_ACTIONS):
                raise Http404()
        deny_local(actor, row.makerspace_id, before=refuse)
    return row


def detail(request, issue):
    from .serializers_issues import IssueReportDetailSerializer
    issue = issue_rows().prefetch_related("events__actor", "events__contact", "photos", "dispatches__contact",
                                          "parts").get(pk=issue.pk)
    from .staff_names import named
    data = IssueReportDetailSerializer(issue, context={"request": request, "actor": request.user}).data
    return named(request.user, issue.makerspace_id, [issue], [data])[0]
