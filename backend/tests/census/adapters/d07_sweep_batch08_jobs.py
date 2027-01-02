"""Machine-service jobs and their queue, lifecycle and consumable controls."""
from contextlib import nullcontext
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch


JOB = "admin-machine-job-"
REQUEST = "admin-machine-service-request-"
BOARD = (JOB + "board", "GET")
CONSUMABLES = JOB + "consumables"
LIST = REQUEST + "list-create"
DETAIL = (REQUEST + "detail", "GET")
BATCH_START = (JOB + "batch-start", "POST")
BATCH_COMPLETE = (JOB + "batch-complete", "POST")
ACCEPTED = {JOB + action for action in ("assign", "reorder", "urgent")} | {REQUEST + "start"}
RUNNING = {REQUEST + "complete", REQUEST + "fail"}
COMPLETED = {REQUEST + "collect", REQUEST + "reprint", JOB + "uncollected"}
CASES = {
    BOARD, DETAIL, BATCH_START, BATCH_COMPLETE, (LIST, "GET"), (LIST, "POST"),
    (CONSUMABLES, "GET"), (CONSUMABLES, "POST"), (JOB + "quote", "POST"),
    *((name, "POST") for name in ACCEPTED | RUNNING | COMPLETED),
}


def new_machine(world):
    # 1290 sweep: add an idle machine within the existing role roster's type scope; backend/apps/machines/service_workflow_start.py:87-100
    from apps.machines.models import Machine
    from tests.census.adapters.d07_sweep_batch07_equipment import local_machine

    return Machine.objects.create(makerspace=world.space, machine_type=local_machine(world).machine_type,
                                  name="D07 service machine", open_to_all_members=True)


def queue_for(world, machine):
    from apps.machines.models import ServiceQueue

    return ServiceQueue.objects.create(makerspace=world.space, machine_type=machine.machine_type,
                                       name="D07 service queue")


def make_job(world, machine, person, *, queue=None, state="pending", past=None):
    # 1290 sweep: exercise real submit, accept, start and complete writers when preparing the prior state; backend/apps/machines/service_workflow_actions.py:47-128,151-180 and service_workflow_start.py:105-170
    from django.utils import timezone
    from apps.machines import role_scope, service_workflow as workflow

    clock = patch.object(timezone, "now", return_value=past) if past is not None else nullcontext()
    with clock:
        # 1290 sweep: lifecycle controls use the machine-backed branch of the shared response model; backend/apps/admin_api/serializers_machine_service.py:65-75
        row = workflow.submit(queue or machine, person, actor=world.actor, member=person,
                              requester_name=person.display_name, contact_email=person.email,
                              contact_phone=person.phone, title="D07 queue job")
        if state in {"accepted", "in_progress", "completed"}:
            row = workflow.accept(row, world.actor, estimated_minutes=30)
        if state in {"in_progress", "completed"}:
            scope = role_scope.manage_scope_for(world.actor, world.space.pk)
            row = workflow.start(row, world.actor, scope, machine_id=machine.pk)
        if state == "completed":
            row = workflow.complete(row, world.actor, actual_minutes=25, consumptions=[])
    return row


def batch_command(case, world, machine, person):
    # 1290 sweep: queue two compatible jobs and start a real batch only when testing completion; backend/apps/admin_api/views_machine_jobs.py:167-199 and backend/apps/machines/service_workflow_batch.py:25-76
    from apps.machines.service_workflow_batch import start_batch

    rows = [make_job(world, machine, person, state="accepted") for _ in range(2)]
    ids = {row.pk for row in rows}
    if case == BATCH_START:
        return {}, {"machine_id": machine.pk, "job_ids": sorted(ids)}, None, (None, ids)
    batch, _ = start_batch(rows, world.actor, machine_id=machine.pk)
    return {"pk": batch.pk}, {"actual_minutes": 40}, None, (batch.pk, ids)


def consumables_command(method, world, machine, job):
    # 1290 sweep: record against an actual definition and show its unfulfilled requirement on GET; backend/apps/machines/views_job_consumables.py:35-81 and consumable_profile_services.py:81-99
    from apps.machines import consumable_profile_services

    profile = consumable_profile_services.create(world.actor, world.space, machine.machine_type,
        {"key": "stock_sheet", "name": "Stock sheet", "unit": "sheet", "required": True, "estimate_by": "staff"})
    body = {"phase": "estimate", "entries": [{"key": profile.key, "quantity": "2.000"}]}
    return {"pk": job.pk}, body if method == "POST" else None, None, profile


def command(op, world):
    from django.utils import timezone
    from apps.machines import job_policy
    from apps.machines.models import MakerspaceMachineTypePricing
    from tests.census.adapters.d07_sweep_batch06_events import member

    name, method = case = op.bare_name, op.method
    machine = new_machine(world)
    person = member(world, "machine-job")
    if case == (LIST, "POST"):
        # 1290 sweep: staff intake must select an active local member and an eligible machine; backend/apps/admin_api/views_machine_service_requests.py:95-136
        return {}, {"machine_id": machine.pk, "requester_id": person.pk, "title": "D07 staff intake"}, None, person
    if case in {BATCH_START, BATCH_COMPLETE}:
        return batch_command(case, world, machine, person)

    past = None
    if name in COMPLETED or case in {DETAIL, (LIST, "GET")}:
        # 1290 sweep: completed work is visible to both the machine staff and the direct-collect partition; backend/apps/machines/service_request_partitions.py:48-62 and service_workflow_collect.py:74-96
        state = "completed"
        if name == JOB + "uncollected":
            past = timezone.now() - timedelta(days=job_policy.UNCOLLECTED_AFTER_DAYS + 1)
    elif name in RUNNING:
        state = "in_progress"
    elif name in ACCEPTED:
        state = "accepted"
    else:
        state = "pending"
    job = make_job(world, machine, person, state=state, past=past)
    bindings = {"pk": job.pk}
    if case == BOARD:
        # 1290 sweep: address the type explicitly and show the seeded pending row in review; backend/apps/admin_api/views_machine_job_board.py:75-108
        return {}, None, {"machine_type_id": machine.machine_type_id}, (machine, job)
    if name == CONSUMABLES:
        return consumables_command(method, world, machine, job)
    if name == JOB + "quote":
        # 1290 sweep: the real pricing kernel must produce a positive job quote; backend/apps/machines/service_workflow_review.py:110-148 and backend/apps/payments/pricing/build_machines.py:30-48
        MakerspaceMachineTypePricing.objects.create(makerspace=world.space, machine_type=machine.machine_type,
                                                    payment_enabled=True, flat_fee=Decimal("12.00"))
        return bindings, {"estimated_minutes": 30}, None, job
    if name == JOB + "reorder":
        peer = make_job(world, machine, person, state="accepted")
        return bindings, {"position": 2}, None, (job, peer)

    # 1290 sweep: use the selected machine and real next-edge facts for board and lifecycle mutations; backend/apps/admin_api/views_machine_jobs.py:107-137 and views_machine_service_actions.py:34-65
    bodies = {
        JOB + "assign": {"machine_id": machine.pk},
        JOB + "urgent": {"urgent": True, "reason": "D07 workshop deadline"},
        REQUEST + "start": {"machine_id": machine.pk},
        REQUEST + "complete": {"actual_minutes": 25, "pickup_location": "D07 shelf"},
        REQUEST + "fail": {"actual_minutes": 15, "reason": "D07 interrupted run", "percent_complete": 50,
                           "code": "operator_error", "fault": "member"},
        REQUEST + "collect": {"collector_name": "D07 collector"},
    }
    return ({} if case == (LIST, "GET") else bindings), bodies.get(name), None, job


def assert_control(op, prepared, response, witness):
    # 1290 sweep: tie each declared response to the addressed job, board lane, batch or profile entry; backend/apps/admin_api/serializers_machine_service.py:53-106 and backend/apps/machines/views_job_consumables.py:35-81
    name, method = case = op.bare_name, op.method
    data, body = response.data, prepared.body
    if case in {BATCH_START, BATCH_COMPLETE}:
        batch_id, ids = witness
        assert data["batch_id"] > 0 and (batch_id is None or data["batch_id"] == batch_id)
        state = "in_progress" if case == BATCH_START else "completed"
        assert {(row["id"], row["status"], row["batch_id"]) for row in data["jobs"]} == {
            (pk, state, data["batch_id"]) for pk in ids}
    elif case == BOARD:
        machine, job = witness
        assert data["machine_type_id"] == machine.machine_type_id
        assert machine.pk in {row["machine_id"] for row in data["lanes"]}
        assert job.pk in {row["id"] for row in data["review"]}
    elif name == CONSUMABLES:
        assert (witness.pk, witness.key) in {(row["id"], row["key"]) for row in data["profile"]}
        assert witness.key in data["missing_required"]
        if method == "POST":
            assert [(row["key"], row["phase"], Decimal(row["quantity"])) for row in data["estimates"]] == [
                (witness.key, "estimate", Decimal("2.000"))]
    elif case == (LIST, "GET"):
        assert (witness.pk, "completed") in {(row["id"], row["status"]) for row in data["results"]}
    elif case == (LIST, "POST"):
        assert (data["requester"]["id"], data["assigned_machine"]["id"], data["status"], data["title"]) == (
            witness.pk, body["machine_id"], "pending", body["title"])
    elif name == REQUEST + "reprint":
        assert data["id"] != witness.pk
        assert (data["reprint_of_id"], data["status"]) == (witness.pk, "accepted")
    elif name == JOB + "reorder":
        from django.utils.dateparse import parse_datetime

        job, peer = witness
        assert (data["id"], data["status"]) == (job.pk, "accepted")
        assert parse_datetime(data["queued_at"]) > (peer.queued_at or peer.created_at)
    else:
        assert data["id"] == witness.pk
        statuses = {REQUEST + "start": "in_progress", REQUEST + "complete": "completed",
                    REQUEST + "fail": "failed", REQUEST + "collect": "collected", JOB + "uncollected": "uncollected",
                    JOB + "assign": "accepted", JOB + "urgent": "accepted", JOB + "quote": "quoted"}
        assert data["status"] == statuses.get(name, witness.status)
        if name == JOB + "quote":
            assert Decimal(data["quote_snapshot"]["total"]) == Decimal("12.00")
        if name == JOB + "assign":
            assert data["preassigned_machine_id"] == body["machine_id"]
        if name == JOB + "urgent":
            assert data["urgent"] is True and data["urgent_reason"] == body["reason"]
        if name == REQUEST + "start":
            assert data["assigned_machine"]["id"] == body["machine_id"]
        if name in RUNNING:
            assert data["actual_minutes"] == body["actual_minutes"]
