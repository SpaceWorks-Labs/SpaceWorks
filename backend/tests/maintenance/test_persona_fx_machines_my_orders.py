"""persona-fx-machines F11: a work order assigned to a Technician reaches them (My jobs + one notice)."""

import pytest
from django.urls import reverse

from apps.maintenance import work_orders
from apps.maintenance.models import WorkOrder
from tests.maintenance.l16_helpers import world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_an_assigned_work_order_is_in_the_technicians_list_and_sends_one_notice(monkeypatch):
    from apps.operations import notice_wiring
    sent = []
    monkeypatch.setattr(notice_wiring, "fanout", lambda **kwargs: sent.append(kwargs) or [])
    w = world("fx-my-orders")
    order = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine,
                                     title="Replace belt", created_by=w.manager)
    other = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Not mine")
    work_orders.assign(w.manager, order, w.tech)

    rows = authenticated_client(w.tech).get(reverse("admin-work-orders", args=[w.space.pk]), {"assignee": "me"})
    assert rows.status_code == 200, rows.content
    assert [row["id"] for row in rows.json()["results"]] == [order.pk]
    assert other.pk not in [row["id"] for row in rows.json()["results"]]
    notices = [row for row in sent if row["event"] == "work_order_assigned"]
    assert len(notices) == 1 and notices[0]["owner"] == w.tech


def test_assignee_me_never_widens_a_manager_to_someone_elses_orders():
    w = world("fx-my-orders-mgr")
    WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Tech's",
                             assignee=w.tech)
    rows = authenticated_client(w.manager).get(reverse("admin-work-orders", args=[w.space.pk]), {"assignee": "me"})
    assert rows.status_code == 200 and rows.json()["results"] == []


def test_an_issues_order_assigned_directly_lists_until_the_issue_is_in_my_jobs():
    """r2 F1 (amends decision 2167): `work_orders.assign` on an issue's order creates no issue assignment,
    so the order must list under `assignee=me`; once the issue is in My jobs it drops out (no duplicate)."""
    from apps.maintenance.models import IssueAssignment, IssueReport
    w = world("fx-my-orders-issue")
    order = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine,
                                     title="Fix the bed", created_by=w.manager)
    issue = IssueReport.objects.create(makerspace=w.space, area="machines", subject_type="machine",
                                       machine=w.machine, source="staff", state="triaged", title=order.title,
                                       work_order=order)
    work_orders.assign(w.manager, order, w.tech)
    assert not IssueAssignment.objects.filter(issue=issue).exists()

    client = authenticated_client(w.tech)
    url = reverse("admin-work-orders", args=[w.space.pk])
    listed = client.get(url, {"assignee": "me"})
    assert listed.status_code == 200, listed.content
    assert [row["id"] for row in listed.json()["results"]] == [order.pk]

    IssueAssignment.objects.create(issue=issue, person=w.tech)
    listed = client.get(url, {"assignee": "me"})
    assert listed.status_code == 200 and listed.json()["results"] == []
