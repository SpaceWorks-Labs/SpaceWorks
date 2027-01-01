"""Review F1 of decision 2441: whoever is taken off a repair issue loses its work order with it."""
import pytest

from apps.audit.models import AuditLog
from apps.maintenance.models import IssueAssignment, WorkOrder
from apps.maintenance.repairs import services_contacts, services_issues
from tests.maintenance.l16_helpers import in_house, world
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


def _assigned(slug, who="im"):
    w = world(slug)
    person = getattr(w, who)
    contact = in_house(w, person)
    issue = services_issues.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Lens")
    services_issues.assign(w.manager, issue, contact=contact)
    order = WorkOrder.objects.get(pk=issue.work_order_id)
    assert order.assignee_id == person.pk
    return w, person, contact, issue, order


def _gone(w, person, order):
    api = authenticated_client(person)
    listed = api.get(f"/api/v1/admin/makerspaces/{w.space.pk}/work-orders")
    assert listed.status_code in {403, 404} or listed.json()["results"] == []
    moved = api.post(f"/api/v1/admin/work-orders/{order.pk}/status", {"status": "in_progress"}, format="json")
    assert moved.status_code in {403, 404}, moved.content
    order.refresh_from_db()
    assert order.status == "open"


@pytest.mark.parametrize("who", ["im", "tech"])
def test_removing_somebody_from_the_issue_ends_their_work_order(who):
    w, person, _contact, issue, order = _assigned(f"wo-rel-{who}", who)

    services_issues.unassign(w.manager, issue, IssueAssignment.objects.get(issue=issue).pk)

    _gone(w, person, order)
    assert order.assignee_id is None
    assert AuditLog.objects.filter(makerspace=w.space, action="work_order.assigned", meta__assigned=False).exists()


def test_the_order_passes_to_whoever_stays_on_the_issue():
    w, person, _contact, issue, order = _assigned("wo-rel-next")
    first = IssueAssignment.objects.get(issue=issue)
    services_issues.assign(w.manager, issue, contact=in_house(w, w.tech))

    services_issues.unassign(w.manager, issue, first.pk)

    order.refresh_from_db()
    assert order.assignee_id == w.tech.pk != person.pk


def test_archiving_the_technician_entry_ends_their_work_order():
    w, person, contact, _issue, order = _assigned("wo-rel-archive")

    services_contacts.archive_contact(w.manager, contact)

    _gone(w, person, order)
    assert order.assignee_id is None


def test_an_order_given_to_somebody_else_stays_with_them():
    w, _person, _contact, issue, order = _assigned("wo-rel-other")
    WorkOrder.objects.filter(pk=order.pk).update(assignee=w.manager)

    services_issues.unassign(w.manager, issue, IssueAssignment.objects.get(issue=issue).pk)

    order.refresh_from_db()
    assert order.assignee_id == w.manager.pk


@pytest.mark.parametrize("next_person", [True, False])
def test_a_restricted_person_left_on_the_issue_does_not_get_the_order(next_person):
    w, _person, _contact, issue, order = _assigned(f"wo-rel-restricted-{next_person}")
    first = IssueAssignment.objects.get(issue=issue)
    blocked = make_member(f"wo-rel-blocked-{w.space.pk}", w.space, "inventory_manager")
    services_issues.assign(w.manager, issue, contact=in_house(w, blocked))
    if next_person:
        services_issues.assign(w.manager, issue, contact=in_house(w, w.tech))
    blocked.access_status = "restricted"
    blocked.save(update_fields=["access_status"])

    services_issues.unassign(w.manager, issue, first.pk)

    expected = w.tech.pk if next_person else None
    listed = authenticated_client(w.manager).get(f"/api/v1/admin/makerspaces/{w.space.pk}/work-orders").json()["results"]
    assert [(row["id"], row["assignee_id"]) for row in listed] == [(order.pk, expected)]
