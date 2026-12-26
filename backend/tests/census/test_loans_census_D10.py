"""Owning request commands x live model choices; one world per operation."""
import inspect
from datetime import timedelta

import pytest
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.hardware_requests import workflow
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.hardware_requests.models import HardwareRequest, PublicProblemReport, PublicToolLoan
from apps.hardware_requests.models import RequesterAccountability, ReturnEvent
from apps.integrations.models_contract import NotificationEnvelope
from tests.census.discovery_census_D10 import choices
from tests.hardware_requests.test_state_census_cx9_wp1r3b import RULES, invoke, prepare
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.census.support_census_D10 import snapshot
from tests.return_helpers import return_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow, pytest.mark.area_lending]
COORDINATOR_EXEMPTIONS = {
    "submit_request": "Creates a new request; existing-row transitions are not its input (creation proof in WP1 R3b).",
    "expire_due_requests": "Fan-out coordinator; each existing row goes through expire_request (bounded/replay proof in WP1 R3b).",
}
COMMANDS = tuple(sorted(name for name in workflow.__all__
                        if inspect.isfunction(getattr(workflow, name)) and name not in COORDINATOR_EXEMPTIONS))


def test_exported_request_operations_have_state_contracts():
    assert set(COMMANDS) == set(RULES)
    assert all(COORDINATOR_EXEMPTIONS.values())


def starting_state(row, product, state, actor, now):
    live, partial = state in {"issued", "partially_returned"}, state == "partially_returned"
    issued = (1 if partial else 2) if live else 0
    reserved = 2 if state == "accepted" else 0
    type(product).objects.filter(pk=product.pk).update(
        available_quantity=10-issued-reserved, issued_quantity=issued, reserved_quantity=reserved)
    row.items.update(issued_quantity=2 if live else 0, returned_quantity=1 if partial else 0,
                     accepted_quantity=2 if live or reserved else 0)
    HardwareRequest.objects.filter(pk=row.pk).update(status=state, requester=actor,
        requester_username=actor.username, return_due_at=now + timedelta(days=1), pickup_until=now)
    row.refresh_from_db()


def assert_actions(audits, actions, row, actor, *, event=None, outcome=False):
    """P2 hardware notices audit each addressed intent (notification_outbox.emit)."""
    count = 1 if outcome else 2 if event else 0
    changes = list(AuditLog.objects.order_by("pk")[audits:])
    assert [item.action for item in changes] == actions + ["notification.intent_created"] * count
    notices = changes[len(actions):]
    assert [item.meta["recipient_id"] for item in notices] == [actor.pk] * count
    assert [item.meta["event"] for item in notices] == [event] * count
    kind = "hardware.outcome" if outcome else "hardware.request"
    assert [item.meta["source_kind"] for item in notices] == [kind] * count
    expected_source = str(changes[0].pk) if outcome else str(row.pk)
    assert [item.meta["source_id"] for item in notices] == [expected_source] * count
    envelopes = [NotificationEnvelope.objects.get(pk=item.target_id) for item in notices]
    assert [(item.makerspace_id, item.recipient_id, item.event, item.source_kind,
             item.source_id, item.audience) for item in envelopes] == [
        (row.makerspace_id, actor.pk, event, kind, expected_source, audience)
        for audience in (["requester"] if outcome else ["requester", "staff"] if event else [])]
    assert [item.makerspace_id for item in notices] == [row.makerspace_id] * count
    assert [item.actor_id for item in notices] == [None] * count
    assert [item.meta["revision"] for item in notices] == [item.revision for item in envelopes]


@pytest.mark.parametrize("name", COMMANDS)
def test_every_request_command_from_every_choice(name, monkeypatch):
    _, actor, product, row, issue, returned, now = prepare(False, "issued", monkeypatch)
    allowed, destination, actions = RULES[name]
    for state in choices(HardwareRequest):
        with rolled_back():
            starting_state(row, product, state, actor, now)
            if name == "close_returned_with_issue":
                loan = PublicToolLoan.objects.create(
                    makerspace=row.makerspace, requester=actor, request=row,
                    target_type="direct", target_id=row.pk, status="returned",
                )
                report = PublicProblemReport.objects.create(
                    makerspace=row.makerspace, requester=actor, request=row, loan=loan,
                )
            before, audits = snapshot(), AuditLog.objects.count()
            if state not in allowed:
                if name == "expire_request":
                    # A sweeper's documented non-candidate result is a no-op.
                    assert invoke(name, actor, row, issue, returned, now) is None
                else:
                    error = ValidationError if name == "renew_loan" else workflow.InvalidTransition
                    with pytest.raises(error) as failure:
                        invoke(name, actor, row, issue, returned, now)
                    assert response_pair(workflow_exception_handler(failure.value, {})) == (
                        (400, "loan_not_active") if name == "renew_loan" else (409, "invalid_transition"))
                assert snapshot() == before, (name, state)
                assert AuditLog.objects.count() == audits
                continue
            result = invoke(name, actor, row, issue, returned, now)
            row.refresh_from_db()
            product.refresh_from_db()
            assert result.pk == row.pk
            assert row.status == (destination or state), (name, state)
            event = {"accept_request": "accepted", "reject_request": "rejected", "issue_request": "issued",
                     "return_items": "returned", "cancel_request": "cancelled", "expire_request": "expired",
                     "set_return_due": "return_due_changed"}.get(name)
            assert_actions(audits, actions, row, actor, event=event, outcome=name == "set_return_due")
            expected = ((8, 2, 0) if name == "accept_request" else (8, 0, 2) if name == "issue_request"
                        else (10, 0, 0) if name in {"return_items", "cancel_request", "expire_request", "reject_request",
                                                   "close_returned_with_issue"}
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
            if name == "renew_loan":
                assert (row.renewal_count, row.return_due_at) == (1, now + timedelta(days=4))
            elif name == "close_returned_with_issue":
                logged = AuditLog.objects.get(action="request.closed_with_issue", target_id=str(row.pk))
                assert logged.meta == {"problem_report_id": report.pk}
            elif name == "set_return_due":
                assert row.return_due_at == now + timedelta(days=7)
            if destination:
                after = snapshot()
                if name == "expire_request":
                    assert invoke(name, actor, row, issue, returned, now) is None
                else:
                    with pytest.raises(workflow.InvalidTransition) as failure:
                        invoke(name, actor, row, issue, returned, now)
                    assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
                assert snapshot() == after


@pytest.mark.parametrize("outcome", ["partial", "damaged", "missing"])
def test_each_return_destination_from_every_returnable_state(outcome, monkeypatch):
    _, actor, product, row, _issue, evidence, now = prepare(False, "issued", monkeypatch)
    for status in choices(HardwareRequest):
        if status not in RULES["return_items"][0]:
            continue  # Every forbidden choice is exercised by the command matrix above.
        with rolled_back():
            starting_state(row, product, status, actor, now)
            prior = int(status == "partially_returned")
            row.items.update(requested_quantity=2+prior, accepted_quantity=2+prior,
                issued_quantity=2+prior, returned_quantity=prior)
            type(product).objects.filter(pk=product.pk).update(available_quantity=8, issued_quantity=2)
            body = return_payload(row, evidence, remark="D10 counted return")
            body["resolutions"][0].update(returned=1, damaged=int(outcome == "damaged"), missing=int(outcome == "missing"))
            audits, events, issues = AuditLog.objects.count(), ReturnEvent.objects.count(), RequesterAccountability.objects.count()
            result = workflow.return_items(actor, row, evidence.pk, body["remark"], body["box_code"], body["resolutions"])
            row.refresh_from_db()
            product.refresh_from_db()
            evidence.refresh_from_db()
            target = "partially_returned" if outcome == "partial" else "closed_with_issue"
            assert (result.pk, row.status, evidence.consumption_state) == (row.pk, target, "consumed")
            assert (product.available_quantity, product.issued_quantity, product.damaged_quantity, product.lost_quantity) == (
                9, int(outcome == "partial"), int(outcome == "damaged"), int(outcome == "missing"))
            assert list(row.items.values_list("returned_quantity", "damaged_quantity", "missing_quantity")) == [
                (prior+1, int(outcome == "damaged"), int(outcome == "missing"))]
            assert ReturnEvent.objects.count() == events + 1
            assert RequesterAccountability.objects.count() == issues + int(outcome != "partial")
            actions = ([] if outcome == "partial" else ["item." + outcome]) + [
                "request." + target, "evidence.attached", "box.scanned"]
            assert_actions(audits, actions, row, actor, event=target)
