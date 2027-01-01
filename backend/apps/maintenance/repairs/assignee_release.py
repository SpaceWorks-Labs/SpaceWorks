"""Whoever is taken off a repair issue loses the work order that issue carries (decision 2441).

Putting somebody on an issue makes them the order's assignee (`services_issues._sync_assignee`),
and an assignee sees and works the order, so leaving the issue has to end that too. The order
passes to somebody who stays on the issue, else to nobody. Finished orders keep their name.
Callers hold the makerspace lock and have checked the manager's authority.
"""

from apps.audit.services import record

from .authority import assigned_q, works_own_order


def _stays(issue):
    """The first person left on the issue who may work its order; a restricted account would only block it."""
    for row in issue.assignments.select_related("person", "contact__person").order_by("pk"):
        person = row.person or (row.contact.person if row.contact and not row.contact.is_archived else None)
        if person is not None and works_own_order(person, issue.makerspace_id):
            return person
    return None


def release_orders(actor, person, issue_ids):
    """`issue_ids` are the issues `person` was just taken off."""
    if person is None:
        return
    from apps.maintenance.models import IssueReport, WorkOrder

    still_on = IssueReport.objects.filter(assigned_q(person)).values("pk")
    left = IssueReport.objects.filter(pk__in=issue_ids, work_order__isnull=False).exclude(pk__in=still_on)
    for issue in left.order_by("pk"):
        order = WorkOrder.objects.select_for_update(of=("self",)).filter(
            pk=issue.work_order_id, assignee_id=person.pk, status__in=WorkOrder.OPEN_STATUSES).first()
        if order is None:
            continue
        order.assignee = _stays(issue)
        order.save(update_fields=["assignee", "updated_at"])
        record(actor, "work_order.assigned", makerspace=issue.makerspace, target=order,
               meta={"work_order_id": order.pk, "subject_type": order.subject_type,
                     "assigned": order.assignee_id is not None})
