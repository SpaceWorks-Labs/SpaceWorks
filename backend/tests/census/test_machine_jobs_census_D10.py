"""All discovered audited machine-job commands x every real model status."""
from datetime import timedelta
from importlib import import_module

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.machines import service_workflow_review as review
from apps.machines.models import Machine, MachineServiceRequest
from apps.machines.service_errors import ServiceInvalidTransition
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.test_job_flow import priced
from tests.machines.test_workflow_census_cx9_wp2r3a import POLICY, arguments, commands
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back

pytestmark = [pytest.mark.django_db, pytest.mark.area_machine_service, pytest.mark.area_machines]
DESTINATIONS = {
    "accept": "accepted", "reject": "rejected", "start": "in_progress", "complete": "completed",
    "fail": "failed", "close_failed": "failed", "collect": "collected", "mark_uncollected": "uncollected", "cancel": "cancelled",
    "create_reprint": "accepted", "request_changes": "changes_requested", "resubmit": "pending",
    "send_quote": "quoted", "approve_quote": "accepted", "decline_quote": "cancelled",
    "promote_prepaid": "accepted", "reorder": None, "pin_urgent": None, "assign_machine": None,
}
EVENTS = {
    "create_reprint": "reprint_created", "request_changes": "changes_requested", "resubmit": "resubmitted",
    "send_quote": "quoted", "approve_quote": "quote_approved", "decline_quote": "quote_declined",
    "promote_prepaid": "prepaid_queued", "reorder": "reordered", "pin_urgent": "urgent_pinned",
    "assign_machine": "machine_preassigned", "mark_uncollected": "uncollected",
    "accept": "accepted", "reject": "rejected", "start": "started", "complete": "completed",
    "fail": "failed", "close_failed": "failed_closed", "collect": "collected", "cancel": "cancelled",
}
NOOP_EXEMPTIONS = {
    "promote_prepaid": "Settlement sweep returns None for non-quoted/non-prepaid/non-settled candidates, without mutation.",
    "cancel:cancelled": "Cancellation intentionally returns an already-cancelled job unchanged, with no repeated audit.",
}
COMMAND_EXEMPTIONS = {
    "submit": "Creates the source row; it has no incoming job status to transition from.",
    "_requeue": "After-commit coordinator delegates the stateful work to create_reprint, which has a case.",
}


@pytest.fixture
def job_world(db):
    return member_world(False)


def test_machine_job_operation_discovery_has_no_missing_policy():
    assert set(commands()) == set(POLICY) | set(COMMAND_EXEMPTIONS)
    assert set(DESTINATIONS) == set(EVENTS) == set(POLICY)
    assert all(COMMAND_EXEMPTIONS.values())


def seed(w, operation, status):
    quote = {}
    if operation in {"approve_quote", "decline_quote"}:
        template = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue,
            requester=w.member, member=w.member, title="D10 quote fixture")
        template = review.send_quote(template, w.actor, estimated_minutes=1)
        quote = {name: getattr(template, name) for name in (
            "quote_snapshot", "quote_digest", "quoted_at", "quote_expires_at", "handled_by", "estimated_minutes")}
    # Construct the incoming state, as the existing WP2 census does. The guarded
    # queryset intentionally refuses status UPDATE; do not bypass that guard.
    row = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue,
        requester=w.member, member=w.member, title="D10 retained job", status=status,
        assigned_machine=w.machine if status == "in_progress" else None,
        completed_at=timezone.now() - timedelta(days=20) if status == "completed" else None,
        changes_requested_at=timezone.now() - timedelta(hours=1),
        prepay=operation == "promote_prepaid",
        quote_approved_at=timezone.now() if operation == "promote_prepaid" else None,  # only an agreed price queues
        failure_outcome="staff_decide" if status == "failed" else "", **quote)
    Machine.objects.filter(pk=w.machine.pk).update(status="running" if status == "in_progress" else "idle")
    row.refresh_from_db()
    w.machine.refresh_from_db()
    return row


def expected_actions(operation, status):
    if operation == "cancel" and status == "cancelled":
        return []
    if operation == "start":
        return ["machine.status_changed", "machine_service.assigned", "machine_service.started"]
    prefix = ["machine.status_changed"] if operation in {"complete", "fail", "cancel"} and status == "in_progress" else []
    event = "requoted" if operation == "send_quote" and status == "quoted" else EVENTS[operation]
    return prefix + ["machine_service." + event]


@pytest.mark.parametrize("operation", sorted(DESTINATIONS))
def test_machine_job_command_from_every_choice(job_world, operation):
    w = job_world
    if operation in {"send_quote", "approve_quote", "decline_quote"}:
        priced(w)
    if operation == "promote_prepaid":
        # Decision 184 G3: a prepaid quote becomes free when machine charges turn off.
        type(w.space).objects.filter(pk=w.space.pk).update(
            enabled_features=sorted(set(w.space.enabled_features) - {"charges.machines"}))
        w.space.refresh_from_db()
    module, symbol = commands()[operation]
    function = getattr(import_module(module), symbol)
    for status in choices(MachineServiceRequest):
        with rolled_back():
            row = seed(w, operation, status)
            args, kwargs = arguments(operation, w, row)
            if operation == "approve_quote":
                kwargs["digest"] = row.quote_digest
            before, audits, count = snapshot(), AuditLog.objects.count(), MachineServiceRequest.objects.count()
            if status not in POLICY[operation]:
                if operation == "promote_prepaid":
                    assert function(*args, **kwargs) is None
                else:
                    with pytest.raises(ServiceInvalidTransition) as failure:
                        function(*args, **kwargs)
                    assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "service_invalid_transition")
                assert snapshot() == before, (operation, status)
                assert AuditLog.objects.count() == audits
                continue
            result = function(*args, **kwargs)
            row.refresh_from_db()
            assert result.status == (DESTINATIONS[operation] or status)
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == expected_actions(operation, status)
            assert MachineServiceRequest.objects.count() == count + int(operation == "create_reprint")
            if operation == "create_reprint":
                assert (result.reprint_of_id, row.status, result.member_id) == (row.pk, status, w.member.pk)
            else:
                assert (result.pk, row.status) == (row.pk, DESTINATIONS[operation] or status)
            if operation == "cancel" and status == "cancelled":
                assert snapshot() == before
            if operation in {"complete", "fail", "cancel", "start"}:
                w.machine.refresh_from_db()
                assert w.machine.status == ("running" if operation == "start" else "idle")
