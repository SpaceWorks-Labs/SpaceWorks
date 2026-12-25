"""Requests-hub sources for incident triage, to-buy proposals and technician work orders (COMP-1, decision 976).

Each type borrows the scope its own staff screen uses, so the hub never widens what a role can already see:

* `incident_triage` -- the incident register's `visible_incidents` reach (Space Manager everything; an area manager
  their area, machines narrowed to their machine scope), only while `safety.incidents` is on and only for an actor who
  may record incidents. The reporter's own read right is deliberately not a staff queue.
* `to_buy_proposal` -- To-Buy lines still `requested`, through `procurement.access.scope_items` (stream and
  machine-type reach, and a stream whose parent switch is off is hidden).
* `work_order` -- open work orders through the work-order list's own `visible` (machine scope, `edit_inventory`,
  `manage_bookings`, and a Technician's assigned or covered orders), each subject kind behind its maintenance switch.

None of them offers an inline decision: triage, approval and the work itself happen on the owning page.
"""

from apps.accounts import rbac
from apps.audit.areas import READER_ACTIONS
from apps.makerspaces.platform import feature_enabled

from .registry import Source, hub_row

A = rbac.Action
#: What opens the incident register (`incidents.scope.is_staff_reader`).
READERS = (A.MANAGE_MAKERSPACE, *READER_ACTIONS)


def _incident_available(actor, space):
    from apps.maintenance.incidents import scope
    return scope.incidents_on(space) and scope.can_record(actor, space)


def _incidents(actor, space, now):
    from apps.maintenance.incidents import scope
    from apps.maintenance.incidents.models import Incident
    return scope.visible_incidents(actor, space).filter(
        status__in=(Incident.Status.REPORTED, Incident.Status.TRIAGED)).select_related("reporter")


INCIDENT = Source(
    key="incident_triage", area="safety", statuses=("reported", "triaged"), created="created_at",
    requester="reporter", search=("title",), staff_requester=READERS, member_requester=True,
    available=_incident_available, queryset=_incidents,
    project=lambda row, now: hub_row(INCIDENT, row, title=row.title, status=row.status, created_at=row.created_at,
                                     requester=row.reporter, subtitle=row.severity, now=now,
                                     tab="incidents", filters={"id": row.pk}),
)


def _to_buy_available(actor, space):
    from apps.procurement import access
    return bool(access.can_use(actor, space.pk) and access.switched_kinds(space.pk))


def _to_buy(actor, space, now):
    from apps.procurement import access
    from apps.procurement.models import ToBuyItem
    return access.scope_items(ToBuyItem.objects.all(), actor, space.pk).filter(
        status=ToBuyItem.Status.REQUESTED).select_related("created_by")


TO_BUY = Source(
    key="to_buy_proposal", area="lending", statuses=("requested",), requester="created_by", search=("name",),
    staff_requester=(A.EDIT_INVENTORY, A.MANAGE_PRINTING),
    available=_to_buy_available, queryset=_to_buy,
    project=lambda row, now: hub_row(TO_BUY, row, title=row.name, status=row.status, created_at=row.created_at,
                                     requester=row.created_by, now=now, tab="tobuy", filters={"id": row.pk}),
)


def _work_order_available(actor, space):
    switches = ("machines.maintenance", "inventory.maintenance", "bookings.room_maintenance")
    return any(feature_enabled(space, key) for key in switches) and any(
        rbac.can(actor, action, space.pk) for action in (A.MANAGE_MACHINES, A.EDIT_INVENTORY, A.MANAGE_BOOKINGS,
                                                         A.WORK_REPAIRS))


def _work_orders(actor, space, now):
    from apps.maintenance.models import WorkOrder
    from apps.maintenance.views_work_orders import visible
    return visible(actor, space).filter(status__in=WorkOrder.OPEN_STATUSES).select_related("created_by", "assignee")


WORK_ORDER = Source(
    key="work_order", area="repairs", statuses=("open", "in_progress", "on_hold"), due="due_on", due_is_date=True,
    requester="created_by", assignee="assignee", search=("title",),
    staff_requester=(A.MANAGE_MACHINES, A.EDIT_INVENTORY, A.MANAGE_BOOKINGS, A.WORK_REPAIRS),
    available=_work_order_available, queryset=_work_orders,
    project=lambda row, now: hub_row(WORK_ORDER, row, title=row.title, status=row.status, created_at=row.created_at,
                                     requester=row.created_by, assignee=row.assignee, due_at=row.due_on,
                                     subtitle=row.priority, now=now, tab="repairs", filters={"id": row.pk}),
)

SOURCES = (INCIDENT, TO_BUY, WORK_ORDER)
