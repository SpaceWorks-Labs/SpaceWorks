"""Every exported row command x every real HardwareRequest status.

Fixtures set starting states; all observed changes use the workflow service.
Creation and the fan-out expiry coordinator have separate contracts below.
"""
import inspect
from datetime import timedelta

import pytest
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.hardware_requests import workflow
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.hardware_requests.models import HardwareRequest, PublicProblemReport, PublicToolLoan
from apps.hardware_requests.workflow_utils import locked_request
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_issued_request, return_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_guest_handover]
RULES = {
    "accept_request": ({"pending_approval"}, "accepted", ["request.accepted"]),
    "reject_request": ({"pending_approval"}, "rejected", ["request.rejected"]),
    "assign_box": ({"accepted"}, None, ["box.assigned", "box.scanned"]),
    "issue_request": ({"accepted"}, "issued", ["evidence.attached", "request.issued"]),
    "return_items": ({"issued", "partially_returned"}, "returned",
                     ["request.returned", "evidence.attached", "box.scanned"]),
    "declare_lost": ({"issued", "partially_returned"}, "closed_with_issue",
                     ["item.missing", "request.closed_with_issue"]),
    "set_return_due": ({"accepted", "issued", "partially_returned"}, None, ["request.return_due_updated"]),
    "cancel_request": ({"pending_approval", "accepted"}, "cancelled", ["request.cancelled"]),
    "close_returned_with_issue": ({"returned"}, "closed_with_issue", ["request.closed_with_issue"]),
    "expire_request": ({"accepted"}, "expired", ["request.expired"]),
    "renew_loan": ({"issued", "partially_returned"}, None, ["request.renewed"]),
}
EXPORTS = {name for name in workflow.__all__ if inspect.isfunction(getattr(workflow, name))}
COORDINATORS = {"submit_request", "expire_due_requests"}
COMMANDS = tuple(sorted(EXPORTS - COORDINATORS))


def test_workflow_export_census_has_no_unclassified_command():
    assert EXPORTS == set(RULES) | COORDINATORS
    assert set(COMMANDS) == set(RULES)


def prepare(native, state, monkeypatch):
    space, client, actor, product, issue, returned = handout_world(native, monkeypatch)
    space.enabled_features = sorted(set(space.enabled_features) | {"loans.renewals", "loans.pickup_windows"})
    space.save(update_fields=["enabled_features"])
    MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={
        "loan_renewal_mode": "auto", "loan_max_renewals": 2, "loan_renewal_days": 3})
    row = make_issued_request(space, actor, [(product, 2)])
    item = row.items.get()
    live = state in {"issued", "partially_returned"}
    partial = state == "partially_returned"
    issued, reserved = ((1 if partial else 2), 0) if live else (0, 2 if state == "accepted" else 0)
    type(product).objects.filter(pk=product.pk).update(
        available_quantity=10-issued-reserved, issued_quantity=issued, reserved_quantity=reserved)
    type(item).objects.filter(pk=item.pk).update(issued_quantity=2 if live else 0,
        returned_quantity=1 if partial else 0, accepted_quantity=2 if live or reserved else 0)
    now = timezone.now()
    HardwareRequest.objects.filter(pk=row.pk).update(status=state, requester=actor,
        requester_username=actor.username, return_due_at=now + timedelta(days=1), pickup_until=now)
    row.refresh_from_db()
    return space, actor, product, row, issue, returned, now


def invoke(name, actor, row, issue, returned, now):
    function = getattr(workflow, name)
    if name == "accept_request":
        return function(actor, row)
    if name == "reject_request":
        return function(actor, row, "Unavailable — عُدّة 🔧")
    if name == "assign_box":
        return function(actor, row, row.assigned_box.code)
    if name == "issue_request":
        return function(actor, row, issue.pk, "Counted — أدوات 🔧")
    if name == "return_items":
        body = return_payload(row, returned, remark="Returned — أدوات 🔧")
        return function(actor, row, returned.pk, body["remark"], body["box_code"], body["resolutions"])
    if name == "declare_lost":
        return function(actor, row, reason="not_returned", remark="Three calls — أدوات 🔧")
    if name == "set_return_due":
        return function(actor, row, now + timedelta(days=7))
    if name == "cancel_request":
        return function(actor, row, by_owner=False, reason="Cancelled — أدوات 🔧")
    if name == "expire_request":
        return function(row, now=now)
    if name == "close_returned_with_issue":
        report = PublicProblemReport.objects.get(request=row)
        with transaction.atomic():
            locked = locked_request(row)
            function(locked, actor, problem_report_id=report.pk)
            return locked
    assert name == "renew_loan"
    return function(actor, row, staff=True)


@pytest.mark.parametrize("state", HardwareRequest.Status.values)
@pytest.mark.parametrize("name", COMMANDS)
def test_every_row_command_enforces_state_and_exact_stock_evidence_audit(name, state, monkeypatch):
    _, actor, product, row, issue, returned, now = prepare(False, state, monkeypatch)
    allowed, destination, actions = RULES[name]
    if name == "close_returned_with_issue":
        loan = PublicToolLoan.objects.create(
            makerspace=row.makerspace, requester=row.requester, request=row,
            target_type="direct", target_id=row.pk, status="returned",
        )
        report = PublicProblemReport.objects.create(
            makerspace=row.makerspace, requester=row.requester, request=row, loan=loan,
        )
    before, audits = snapshot(), AuditLog.objects.count()
    if state not in allowed:
        if name == "expire_request":
            assert invoke(name, actor, row, issue, returned, now) is None
        else:
            expected_error = ValidationError if name == "renew_loan" else workflow.InvalidTransition
            with pytest.raises(expected_error) as failure:
                invoke(name, actor, row, issue, returned, now)
            response = workflow_exception_handler(failure.value, {})
            assert response_pair(response) == ((400, "loan_not_active") if name == "renew_loan"
                                               else (409, "invalid_transition"))
        assert snapshot() == before
        return
    result = invoke(name, actor, row, issue, returned, now)
    row.refresh_from_db()
    product.refresh_from_db()
    assert result.pk == row.pk
    assert row.status == (destination or state)
    assert [a for a in list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) if a != "notification.intent_created"] == actions
    expected = ((8, 2, 0) if name == "accept_request" else (8, 0, 2) if name == "issue_request"
                else (10, 0, 0) if name in {"return_items", "cancel_request", "expire_request", "reject_request", "close_returned_with_issue"}
                else (9 if state == "partially_returned" else 8, 0, 0) if name == "declare_lost"
                else (8, 2, 0) if state == "accepted"
                else (9, 0, 1) if state == "partially_returned" else (8, 0, 2))
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == expected
    if name == "declare_lost":  # only what was still out moves to lost
        assert product.lost_quantity == (1 if state == "partially_returned" else 2)
    if name in {"issue_request", "return_items"}:
        photo = issue if name == "issue_request" else returned
        photo.refresh_from_db()
        assert photo.consumption_state == "consumed"
    if name == "close_returned_with_issue":
        assert (row.closed_by_id, row.closed_at is not None) == (actor.pk, True)
        assert AuditLog.objects.get(action="request.closed_with_issue", target_id=str(row.pk)).meta == {
            "problem_report_id": report.pk,
        }
        issue.refresh_from_db()
        returned.refresh_from_db()
        assert (issue.consumption_state, returned.consumption_state) == ("legacy_unknown", "legacy_unknown")
    if name == "renew_loan":
        assert (row.renewal_count, row.return_due_at) == (1, now + timedelta(days=4))
    elif name == "set_return_due":
        assert row.return_due_at == now + timedelta(days=7)
    elif name == "reject_request":
        assert row.rejection_reason == "Unavailable — عُدّة 🔧"
    if destination:
        after = snapshot()
        # Terminal commands conflict; expiry intentionally ignores already-closed rows.
        if name == "expire_request":
            assert invoke(name, actor, row, issue, returned, now) is None
        else:
            with pytest.raises(workflow.InvalidTransition) as failure:
                invoke(name, actor, row, issue, returned, now)
            assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
        assert snapshot() == after


def test_creation_coordinator_creates_one_pending_request_with_exact_audit(monkeypatch):
    from tests.hardware_requests.test_new_states import submit
    space, actor, product, _, _, _, _ = prepare(False, "draft", monkeypatch)
    audits, count = AuditLog.objects.count(), HardwareRequest.objects.count()
    row = submit(space, actor, product, 1)
    assert (row.status, row.requester_id, row.makerspace_id) == ("pending_approval", actor.pk, space.pk)
    assert HardwareRequest.objects.count() == count + 1
    item = row.items.get()
    assert (item.product_id, item.requested_quantity, item.accepted_quantity) == (product.pk, 1, 0)
    assert [a for a in list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) if a != "notification.intent_created"] == ["request.submitted"]


def test_expiry_coordinator_is_bounded_and_replay_is_inert(monkeypatch):
    _, _, product, row, _, _, now = prepare(False, "accepted", monkeypatch)
    audits = AuditLog.objects.count()
    assert workflow.expire_due_requests(now=now, limit=1) == {"expired": 1, "skipped": 0, "lapsed": 0}
    row.refresh_from_db()
    product.refresh_from_db()
    assert (row.status, product.available_quantity, product.reserved_quantity) == ("expired", 10, 0)
    assert [a for a in list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) if a != "notification.intent_created"] == ["request.expired"]
    before = snapshot()
    assert workflow.expire_due_requests(now=now, limit=1) == {"expired": 0, "skipped": 0, "lapsed": 0}
    assert snapshot() == before
