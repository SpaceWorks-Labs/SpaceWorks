"""Round 29 shard 02 (decisions 627, 760, 996): membership standing chips, no-show window, machine session day filter.

* ``reports_membership_revenue._space_rows``  the same computation as ``build_membership_revenue`` (round 27), driven directly (the builder only loops spaces)
* ``admin_api.member_register_filters.term_chip_member_ids``  chip ``expiring`` = standing ``ending_soon`` (``ends_at <= now + 30 days``, inclusive), ``active`` = active or ending soon
* ``admin_api.views_machine_job_board._no_shows``  a member with ``NO_SHOW_LIMIT`` (3) uncollected jobs whose ``uncollected_at >= now - 180 elapsed days`` is listed (inclusive)
* ``admin_api.views_machine_sessions._filter``  ``since`` / ``until`` are LOCAL days: a session counts when its ``started_at`` lies in ``[start, end)`` of the day
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, NY, window_case
from tests.census.round11_r26b_world_census_D04 import IN, OUT, column_case, key
from tests.census.round11_r27_01_census_D04 import late, revenue_view, term_ends, gap_then_return
from tests.census.round11_r29_01_census_D04 import SOON, soon_probes
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE  # noqa: F401


def space_rows_call(invoke, tenant, window, case):
    return NS(records=invoke(tenant.space, window, late(case), False, None, "day"))


def chip_call(invoke, tenant, window, case):
    return {chip: invoke(tenant.space, chip, case.now) for chip in ("expiring", "active")}


def chip_view(found):
    return {chip: len(ids) for chip, ids in found.items()}


def uncollected(tenant, value):
    from apps.machines.models import MachineServiceRequest, MachineType
    from apps.machines.models_service_requests import ServiceQueue
    tag, member = uuid4().hex[:8], new_user("r29")
    kind = fill(MachineType, tenant.ctx, makerspace=tenant.space, name="Census " + tag, slug="census-" + tag)
    queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, machine_type=kind, name="Census " + tag)
    rows = [fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=queue, member=member, status=MachineServiceRequest.Status.UNCOLLECTED,
                 completed_at=value - timedelta(days=1), uncollected_at=value) for _ in range(3)]
    return rows[-1]


def no_shows_call(invoke, tenant, at, row):
    return invoke(tenant.space, [row.member_id])


def machine(tenant):
    tenant.kind, tenant.machine = new_machine(tenant.space, "r29s")


def sessions_call(invoke, tenant, window):
    from apps.machines.models import MachineSession
    day = window[0].astimezone(NY).date().isoformat()
    rows = invoke(MachineSession.objects.filter(makerspace=tenant.space), {"since": day, "until": day}, tenant.space)
    return sorted(rows.values_list("pk", flat=True))


def session_at(tenant, at, i):
    from apps.machines.models import MachineSession
    return fill(MachineSession, tenant.ctx, makerspace=tenant.space, machine=tenant.machine, machine_type=tenant.kind, source=MachineSession.Source.values[0],
                started_at=at, ended_at=at + timedelta(hours=1), member=tenant.member)


_R, _F, _J, _V = "operations.reports_membership_revenue", "admin_api.member_register_filters", "admin_api.views_machine_job_board", "admin_api.views_machine_sessions"
_rows, _chip, _shows, _filter = key(_R, "_space_rows"), key(_F, "term_chip_member_ids"), key(_J, "_no_shows"), key(_V, "_filter")
CASES = {
    _rows: column_case(_rows, space_rows_call, revenue_view,
                       ((term_ends, {"churned_members": (OUT, IN, IN, OUT), "recurring_members": (OUT, OUT, OUT, IN), "reactivated_members": (OUT,) * 4}),
                        (gap_then_return, {"reactivated_members": (OUT, IN, IN, OUT), "churned_members": (OUT,) * 4}))),
    _chip: column_case(_chip, chip_call, chip_view, ((SOON[0][0], {"expiring": (IN, IN, OUT, OUT), "active": (IN, IN, IN, IN)}),), soon_probes, calendar=False),
    _shows: liveness(_shows, ((uncollected, "live_gte", timedelta(days=180)),), no_shows_call, flag=False, expect=lambda row: row.member_id),
    _filter: window_case(_filter, sessions_call, ((session_at, HALF_OPEN),), setup=machine),
}
DATABASE_CASES = set(CASES)
