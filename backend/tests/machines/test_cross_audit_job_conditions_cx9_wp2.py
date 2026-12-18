"""CX9 WP2: exact job state refusals, quote clocks and batch rollback."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines import service_workflow_review as review
from apps.machines.models import Machine, MachineJobBatch, MachineServiceRequest
from apps.payments.models import Payment
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.machines.test_job_flow import priced
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machine_service]
STATES = ("pending", "changes_requested", "quoted", "accepted", "in_progress",
          "completed", "failed", "collected", "uncollected", "rejected", "cancelled")
# Independent expected policy: do not derive the oracle from the workflow's _ALLOWED.
# service_workflow_actions.accept explicitly refuses quoted jobs: the owner approves them.
ALLOWED = {"accept": {"pending"}, "reject": {"pending", "changes_requested", "quoted"},
           "start": {"accepted"}, "complete": {"in_progress"}, "fail": {"in_progress"},
           "collect": {"completed"}}
FORBIDDEN = [(verb, state) for verb, allowed in ALLOWED.items() for state in STATES if state not in allowed]


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in
            (MachineServiceRequest, MachineJobBatch, Machine, Payment, AuditLog)]


def payload(verb, w):
    return {"reject": {"reason": "Cannot run this job"}, "start": {"machine_id": w.machine.pk},
            "complete": {"actual_minutes": 1},
            "fail": {"actual_minutes": 1, "reason": "File error", "percent_complete": 0},
            "collect": {"collector_name": "Maker"}}.get(verb, {})


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb,state", FORBIDDEN)
def test_every_forbidden_job_edge_is_typed_and_attempts_no_write(native, verb, state):
    w = member_world(native)
    row = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue, requester=w.member,
        member=w.member, title="Seeded state", status=state)
    staff = client_for(w.actor, w.space, native)
    before = snapshot()
    with no_domain_writes():
        response = command(staff, "admin-machine-service-request-" + verb, "post", [row.pk], payload(verb, w))
    assert response_pair(response) == (409, "service_invalid_transition"), response.data
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("offset,allowed", [(-1, True), (0, False), (1, False)])
def test_quote_approval_expiry_is_exclusive_with_no_refused_charge(native, offset, allowed, monkeypatch):
    w = priced(member_world(native))
    row = review.send_quote(job(w, member=w.member), w.actor, estimated_minutes=10)
    # Move the domain deadline, keeping native authentication at the real clock.
    now = timezone.now()
    MachineServiceRequest.objects.filter(pk=row.pk).update(quote_expires_at=now - timedelta(microseconds=offset))
    monkeypatch.setattr(timezone, "now", lambda: now)
    before = snapshot()
    if allowed:
        response = command(w.client, "member-machine-job-approve-quote", "post", [row.pk], {"digest": row.quote_digest})
        assert response_pair(response) == (200, None)
        row.refresh_from_db()
        assert (row.status, row.quote_approved_at) == ("accepted", now)
        assert AuditLog.objects.filter(action="machine_service.quote_approved", target_id=str(row.pk)).count() == 1
        assert Payment.objects.filter(subject_type="machine_service_request", subject_id=row.pk).count() == 0
    else:
        with no_domain_writes():
            response = command(w.client, "member-machine-job-approve-quote", "post", [row.pk], {"digest": row.quote_digest})
        assert response_pair(response) == (409, "service_invalid_transition")
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_changed_digest_then_approval_replay_never_adds_a_charge_or_audit(native):
    w = priced(member_world(native))
    row = review.send_quote(job(w, member=w.member), w.actor, estimated_minutes=10)
    before = snapshot()
    with no_domain_writes():
        refused = command(w.client, "member-machine-job-approve-quote", "post", [row.pk], {"digest": "0" * 64})
    assert response_pair(refused) == (409, "price_changed")
    assert snapshot() == before
    approved = command(w.client, "member-machine-job-approve-quote", "post", [row.pk], {"digest": row.quote_digest})
    assert response_pair(approved) == (200, None)
    assert approved.data["status"] == "accepted"
    before = snapshot()
    with no_domain_writes():
        replay = command(w.client, "member-machine-job-approve-quote", "post", [row.pk], {"digest": row.quote_digest})
    assert response_pair(replay) == (409, "service_invalid_transition")
    assert snapshot() == before
    assert AuditLog.objects.filter(action="machine_service.quote_approved", target_id=str(row.pk)).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_batch_failure_on_second_job_rolls_back_first_start_machine_batch_and_audits(native):
    w = member_world(native)
    one = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue, requester=w.member,
        member=w.member, title="Accepted first", status="accepted")
    two = job(w, member=w.member)
    # The first start is valid; the second pending job must unwind the entire batch.
    before = snapshot()
    response = command(client_for(w.actor, w.space, native), "admin-machine-job-batch-start", "post", [w.space.pk],
                       {"job_ids": [one.pk, two.pk], "machine_id": w.machine.pk})
    assert response_pair(response) == (409, "service_invalid_transition")
    assert snapshot() == before
    assert MachineJobBatch.objects.filter(makerspace=w.space).count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("offset,allowed", [(-1, False), (0, True), (1, True)])
def test_not_collected_opens_at_exactly_fourteen_days(native, offset, allowed, monkeypatch):
    w = member_world(native)
    now = timezone.now()
    completed = now - timedelta(days=14, microseconds=offset)
    row = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue, requester=w.member,
        member=w.member, title="Ready for pickup", status="completed", completed_at=completed)
    monkeypatch.setattr(timezone, "now", lambda: now)
    before = snapshot()
    response = command(client_for(w.actor, w.space, native), "admin-machine-job-uncollected", "post", [row.pk])
    assert response_pair(response) == ((200, None) if allowed else (409, "service_invalid_transition"))
    if allowed:
        row.refresh_from_db()
        assert (row.status, row.uncollected_at) == ("uncollected", now)
        assert AuditLog.objects.filter(action="machine_service.uncollected", target_id=str(row.pk)).count() == 1
    else:
        assert snapshot() == before
