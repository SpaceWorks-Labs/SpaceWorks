"""GAP-MACH3 (decisions 1150/1169): every repair-issue action on a closed issue.

The live effect of each action is proven in `test_repair_steps_a_cx11b_g3.py` / `test_repair_steps_b_cx11b_g3.py`.
Here the issue is CLOSED (fixed, then closed) or REJECTED, and every action that needs an open issue is the typed
409 `issue_state_invalid` with the issue, its events and its work order unchanged. The decided exceptions are
pinned too: an approved quote may still be decided and paid after the work is closed, and an assignment may still
be removed (history only).
"""
import pytest

from apps.maintenance.models import IssueAssignment, IssueEvent, IssueReport, WorkOrder
from apps.maintenance.repairs import services_issues as svc, services_work as work
from apps.payments import ledger_api
from tests.maintenance.l16_helpers import external, world
from tests.maintenance.route_support_cx11b_g3 import send
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machines]

CLOSED_REFUSED = [
    ("admin-issue-triage", "post", {"priority": "urgent"}),
    ("admin-issue-reject", "post", {"reason": "Duplicate"}),
    ("admin-issue-assign", "post", {"myself": True}),
    ("admin-issue-start", "post", {}),
    ("admin-issue-work-log", "post", {"kind": "remark", "note": "Late remark"}),
    ("admin-issue-parts", "post", {"kind": "needed", "name": "Belt", "quantity": 1}),
    ("admin-issue-quote", "post", {"amount": "12.50", "currency": "inr"}),
    ("admin-issue-fix", "post", {"resolution": "Fixed again"}),
    ("admin-issue-close", "post", {"note": "Again"}),
]


def _open(w):
    return svc.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Broken",
                          description="Retained repair")


def _closed(w):
    row = svc.fix(w.manager, _open(w), resolution="Belt replaced")
    return svc.close(w.manager, row)


def _rejected(w):
    return svc.reject(w.manager, _open(w), reason="Duplicate report")


def _snapshot(row):
    row = IssueReport.objects.get(pk=row.pk)
    order = WorkOrder.objects.get(pk=row.work_order_id) if row.work_order_id else None
    return (row.state, row.resolution, row.closed_at, row.quote_state, IssueEvent.objects.filter(issue=row).count(),
            order.status if order else None)


@pytest.mark.parametrize("make", [_closed, _rejected], ids=["closed", "rejected"])
@pytest.mark.parametrize("name,method,body", CLOSED_REFUSED, ids=[c[0] for c in CLOSED_REFUSED])
def test_a_closed_issue_refuses_the_action_with_the_typed_409_and_changes_nothing(name, method, body, make):
    w = world("gmach3-issue")
    row = make(w)
    before = _snapshot(row)
    response = send(client_for(w.manager, w.space, False), name, [row.pk], method, body)
    assert response_pair(response) == (409, "issue_state_invalid"), getattr(response, "data", None)
    assert _snapshot(row) == before


def test_dispatching_a_closed_issue_is_the_typed_409_before_any_consent_or_send(settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    w = world("gmach3-issue-dispatch")
    row, contact = _closed(w), external(w)
    before = _snapshot(row)
    response = send(client_for(w.manager, w.space, False), "admin-issue-dispatch", [row.pk], "post",
                    {"contact_ids": [contact.pk], "channels": ["email"]})
    assert response_pair(response) == (409, "issue_state_invalid"), getattr(response, "data", None)
    assert _snapshot(row) == before and not row.dispatches.exists()


def test_an_approved_quote_is_still_decided_and_paid_after_the_issue_is_closed_and_a_second_payout_is_refused():
    w = world("gmach3-issue-money")
    contact = external(w)
    row = _open(w)
    row = work.quote(w.manager, row, amount="12.50", currency="inr", contact_id=contact.pk)
    row = svc.fix(w.manager, row, resolution="Belt replaced")
    row = svc.close(w.manager, row)
    client = client_for(w.manager, w.space, False)
    approved = send(client, "admin-issue-approve", [row.pk], "post", {"approve": True, "note": "Proceed"})
    assert approved.status_code == 200 and IssueReport.objects.get(pk=row.pk).quote_state == "approved"
    paid = send(client, "admin-issue-payout", [row.pk], "post", {"amount": "12.50", "method": "cash", "reference": "GM3"})
    assert paid.status_code == 200 and IssueReport.objects.get(pk=row.pk).payout_entry_id is not None
    again = send(client, "admin-issue-payout", [row.pk], "post", {"amount": "12.50", "method": "cash", "reference": "GM3"})
    assert response_pair(again) == (409, "payout_recorded")
    assert IssueReport.objects.get(pk=row.pk).state == "closed"


def test_a_voided_payout_can_be_recorded_again():
    """Voiding the ledger entry is how a repair payout is undone, so the repair counts as unpaid afterwards."""
    w = world("gmach3-issue-repaid")
    row = work.quote(w.manager, _open(w), amount="12.50", currency="inr", contact_id=external(w).pk)
    row = work.decide_quote(w.manager, row, approve=True)
    client = client_for(w.manager, w.space, False)
    body = {"amount": "12.50", "method": "cash"}
    first = send(client, "admin-issue-payout", [row.pk], "post", body).data["payout_entry_id"]
    ledger_api.void(first, w.manager, "Wrong amount")
    assert send(client, "admin-issue-detail", [row.pk], "get", None).data["payout_entry_id"] is None
    second = send(client, "admin-issue-payout", [row.pk], "post", {**body, "amount": "11.00"})
    assert second.status_code == 200 and second.data["payout_entry_id"] not in (None, first)
    assert response_pair(send(client, "admin-issue-payout", [row.pk], "post", body)) == (409, "payout_recorded")


def test_approve_and_payout_on_a_closed_issue_with_no_quote_are_the_typed_409s():
    w = world("gmach3-issue-noquote")
    row = _closed(w)
    client = client_for(w.manager, w.space, False)
    assert response_pair(send(client, "admin-issue-approve", [row.pk], "post", {"approve": True})) == (409, "quote_not_pending")
    assert response_pair(send(client, "admin-issue-payout", [row.pk], "post",
                              {"amount": "12.50", "method": "cash"})) == (409, "quote_not_approved")
    assert IssueReport.objects.get(pk=row.pk).payout_entry_id is None


def test_unassigning_after_close_removes_only_the_assignment_and_records_the_history_event():
    w = world("gmach3-issue-unassign")
    row = svc.assign(w.manager, _open(w), myself=True)
    assignment = IssueAssignment.objects.get(issue=row, person=w.manager)
    row = svc.fix(w.manager, row, resolution="Belt replaced")
    row = svc.close(w.manager, row)
    response = send(client_for(w.manager, w.space, False), "admin-issue-unassign", [row.pk], "post",
                    {"assignment_id": assignment.pk})
    assert response.status_code == 200 and not IssueAssignment.objects.filter(pk=assignment.pk).exists()
    assert IssueReport.objects.get(pk=row.pk).state == "closed"
    assert IssueEvent.objects.filter(issue=row, kind="unassigned").count() == 1
    again = send(client_for(w.manager, w.space, False), "admin-issue-unassign", [row.pk], "post",
                 {"assignment_id": assignment.pk})
    assert again.status_code == 400 and "assignment_id" in again.data


def test_a_reported_issue_refuses_work_log_parts_and_quote_until_it_is_triaged():
    w = world("gmach3-issue-reported")
    from tests.maintenance.repair_routes_cx11b_g3 import reported
    row = reported(w, "machines", "machine", w.machine)
    assert row.state == "reported"
    client = client_for(w.manager, w.space, False)
    before = _snapshot(row)
    for name, body in (("admin-issue-work-log", {"kind": "remark", "note": "Too early"}),
                       ("admin-issue-parts", {"kind": "needed", "name": "Belt", "quantity": 1}),
                       ("admin-issue-quote", {"amount": "12.50", "currency": "inr"}),
                       ("admin-issue-start", {}), ("admin-issue-assign", {"myself": True}),
                       ("admin-issue-close", {})):
        response = send(client, name, [row.pk], "post", body)
        assert response_pair(response) == (409, "issue_state_invalid"), (name, getattr(response, "data", None))
    assert _snapshot(row) == before
