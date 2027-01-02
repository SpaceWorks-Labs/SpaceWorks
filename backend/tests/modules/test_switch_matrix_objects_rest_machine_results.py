"""Exact machine catalogue results; a successful no-op fails these assertions."""
from decimal import Decimal

from apps.machines.models import MachineServiceRequest, MachineUsageEntry, SupervisedUse
from tests.bookings.route_support_cx11b_g1 import fields


def machine_result(op, body, objects, response):
    name, method, data = op.name, op.method, getattr(response, "data", None)
    row = objects[op.target]
    if op.target == "material":
        if method == "DELETE":
            assert not type(row).objects.filter(pk=row.pk).exists()
            return ["machine.material_deleted"]
        fields(row, name=body["name"], colours=["Natural"])
        assert (data["id"], data["name"]) == (row.pk, body["name"])
        return ["machine.material_updated"]
    if name == "machine-type-intake":
        assert data == {"intake_schema": objects["machine_type"].intake_schema}
        return []
    if op.target == "session":
        row.refresh_from_db()
        if name.endswith("stop"):
            assert (row.stop_reason, row.duration_minutes, row.flagged) == ("staff", 20, False)
            assert row.ended_at is not None and row.stopped_by_id is not None
            usage = MachineUsageEntry.objects.get(machine=row.machine, source="session")
            assert (usage.member_id, usage.duration_minutes) == (row.member_id, 20)
            return ["machine_session.stopped"]
        amendment = row.amendments.get()
        if name.endswith("amend"):
            assert (amendment.kind, amendment.minutes, amendment.reason) == ("correct", 12, "Meter checked")
            return ["machine_session.amended"]
        assert (amendment.kind, amendment.minutes) == ("confirm", 20)
        usage = MachineUsageEntry.objects.get(machine=row.machine, source="session")
        assert (usage.member_id, usage.duration_minutes) == (row.member_id, 20)
        return ["machine_session.confirmed"]
    if op.target in {"supervised", "use"}:
        if name == "member-supervised-people":
            assert data == {"results": [{"id": objects["candidate"].pk, "display_name": "Picker candidate"}]}
            return []
        if name == "member-supervised-session":
            assert data["id"] == row.pk and data["machine"] == objects["machine"].pk
            assert [r["user"] for r in data["participants"]] == [objects["booker"].pk]
            return []
        if name.endswith("supervisee-remove"):
            objects["participant"].refresh_from_db()
            assert objects["participant"].removed_at is not None
            return ["machine_session.supervisee_removed"]
        if name.endswith("use-start"):
            use = SupervisedUse.objects.get(session=row)
            assert (use.user_id, use.instructor_id, use.ended_at) == (objects["booker"].pk, row.instructor_id, None)
            return ["machine_session.supervised_use_started"]
        row.refresh_from_db()
        if name.endswith("session-close"):
            assert row.closed_at is not None and row.closed_by_id == row.instructor_id
            return ["machine_session.supervised_closed"]
        assert row.ended_at is not None
        return ["machine_session.supervised_use_ended"]
    if name.endswith("batch-start") or name.endswith("batch-complete"):
        jobs = [MachineServiceRequest.objects.get(pk=objects[k].pk) for k in ("job", "second_job")]
        assert len({j.batch_id for j in jobs}) == 1 and jobs[0].batch_id is not None
        assert [j.assigned_machine_id for j in jobs] == [objects["machine"].pk] * 2
        if name.endswith("batch-start"):
            assert [j.status for j in jobs] == ["in_progress", "in_progress"]
            assert all(j.started_at is not None for j in jobs)
            return ["machine.status_changed", "machine_service.assigned", "machine_service.started",
                    "machine_service.assigned", "machine_service.started"]
        assert [(j.status, j.actual_minutes) for j in jobs] == [("completed", 10), ("completed", 10)]
        assert all(j.completed_at is not None and j.pickup_code for j in jobs)
        return ["machine_service.completed", "machine.status_changed", "machine_service.completed"]
    row.refresh_from_db()
    if name.endswith("consumables"):
        assert [(r["id"], r["key"], r["name"]) for r in data["profile"]] == [(objects["profile"].pk, "paper", "Retained paper")]
        assert data["estimates"] == data["actuals"] == []
        assert data["missing_required"] == ["paper"]
        return []
    if name.endswith("detail"):
        assert (data["id"], data["title"], data["status"]) == (row.pk, "Retained job", "pending")
        return []
    if name.endswith("reorder"):
        from apps.machines.job_order import ordering
        peers = MachineServiceRequest.objects.filter(queue=row.queue, status="accepted").order_by(*ordering())
        assert list(peers.values_list("pk", flat=True)) == [row.pk, objects["second_job"].pk]
        assert row.queued_at < objects["second_job"].queued_at
        return ["machine_service.reordered"]
    if name.endswith("urgent"):
        assert (row.urgent, row.urgent_reason) == (True, body["reason"])
        return ["machine_service.urgent_pinned"]
    if name.endswith("assign"):
        assert row.preassigned_machine_id == body["machine_id"]
        return ["machine_service.machine_preassigned"]
    if name.endswith("request-changes"):
        assert (row.status, row.changes_code, row.changes_message) == ("changes_requested", body["code"], body["message"])
        assert row.changes_requested_at is not None
        return ["machine_service.changes_requested"]
    if name.endswith("quote"):
        assert row.status == "quoted" and row.estimated_minutes == 10
        assert Decimal(row.quote_snapshot["total"]) == Decimal("25.00")
        assert row.quote_snapshot["digest"] == row.quote_digest and row.quote_expires_at > row.quoted_at
        return ["machine_service.quoted"]
    edge = name.rsplit("-", 1)[-1]
    status = {"accept": "accepted", "reject": "rejected", "cancel": "cancelled", "start": "in_progress",
              "complete": "completed", "fail": "failed", "collect": "collected", "uncollected": "uncollected"}[edge]
    assert row.status == status
    if edge in {"reject", "cancel"}:
        assert row.reason == body["reason"]
    if edge == "accept":
        assert row.estimated_minutes == 10 and row.accepted_at is not None
    if edge == "start":
        assert row.assigned_machine_id == objects["machine"].pk and row.started_at is not None
        return ["machine.status_changed", "machine_service.assigned", "machine_service.started"]
    if edge in {"complete", "fail"}:
        assert row.actual_minutes == body["actual_minutes"]
        if edge == "complete":
            assert row.completed_at is not None and row.pickup_code
        else:
            assert (row.fail_code, row.fail_fault, row.reason) == ("other", "member", body["reason"])
        return ["machine.status_changed", "machine_service." + ("completed" if edge == "complete" else "failed"),
                *(["charge.free_by_pricing"] if edge == "fail" else [])]
    if edge in {"collect", "uncollected"}:
        assert getattr(row, "collected_at" if edge == "collect" else "uncollected_at") is not None
    return ["machine_service." + {"accept": "accepted", "reject": "rejected", "cancel": "cancelled",
                                 "collect": "collected", "uncollected": "uncollected"}[edge]]
