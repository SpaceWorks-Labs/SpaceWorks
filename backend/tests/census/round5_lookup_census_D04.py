"""Persisted witnesses for two actual round-four UnsupportedAdapter failures.

Current credentials use a strict expiry predicate. Report claims use inclusive
due admission and advance from the scheduled local cadence (decision 575's
D04-7/8 fix); clocks, RBAC, configuration and ORM queries remain real.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_boundaries import edge_probes
from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.adapters.d04_world import seed_world
from tests.census.round4_lookup_census_D04 import audit_count
from tests.census.scenarios_census_D04 import EDGE, key


def current_credential(case, patch):
    from apps.events.credentials import workflow
    from apps.events.credentials.models import EventRegistrationCredential as Credential
    from apps.events.models import Event, EventRegistration

    world, foreign = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds

    def registration(space):
        event = Event.objects.create(makerspace=space, title="Credential clock", status="published",
            starts_at=start, ends_at=end, timezone_name="America/New_York", registration_audience="accounts")
        return EventRegistration.objects.create(event=event, credential_mode="v2", name="", email="", phone="")

    row, other = registration(world.space), registration(foreign.space)

    def credential(owner, generation, **values):
        return Credential.objects.create(registration=owner, generation=generation,
            token_digest=uuid4().hex + uuid4().hex, token_ciphertext=b"census fixture", key_version=1,
            expires_at=end, **values)

    credential(other, 1)
    credential(row, 1, revoked_at=start, revocation_reason="rotated")
    before = audit_count(world)
    patch.setattr(workflow.timezone, "now", lambda: start)
    yield Probe({"registration": row}, None)
    live = credential(row, 2)
    snapshot = list(Credential.objects.order_by("pk").values())

    def bind(at):
        patch.setattr(workflow.timezone, "now", lambda: at)
        return {"registration": row}

    yield from edge_probes(end, (Probe(expected=live), Probe(), Probe()), bind)
    for mode in ("legacy", "inert"):
        row.credential_mode = mode
        row.save(update_fields=["credential_mode"])
        patch.setattr(workflow.timezone, "now", lambda: start)
        yield Probe({"registration": row}, None)
    row.credential_mode = "v2"
    row.save(update_fields=["credential_mode"])
    yield Probe({"registration": row}, live)
    assert list(Credential.objects.order_by("pk").values()) == snapshot
    assert audit_count(world) == before


def report_claim(case, patch):
    from apps.audit.models import AuditLog
    from apps.operations.models_report_schedules import ReportSchedule as Schedule

    world, foreign = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    # An unknown key has no source dependencies; _claim admits configuration,
    # while run_schedule owns report_unavailable and its audit. No report runs.
    row = Schedule.objects.create(makerspace=world.space, report_key="d04-unavailable",
                                   cadence="daily", next_run_at=start)
    other = Schedule.objects.create(makerspace=foreign.space, report_key="d04-unavailable",
                                     cadence="daily", next_run_at=start)
    other_snapshot = Schedule.objects.filter(pk=other.pk).values().get()
    before = audit_count(world)
    counts = {"delivered": 0, "failed": 0, "skipped": 0}
    # The unknown key's own skip is not under test: only the instant a due schedule is claimed, and the module's skip.
    from apps.makerspaces.platform import module_enabled
    patch.setattr("apps.operations.report_schedule_services._skip_reason",
                  lambda schedule, definition: None if module_enabled(schedule.makerspace, "reports") else "module_disabled:reports")

    def args(at, force=False):
        return {"schedule_id": row.pk, "now": at, "force": force, "counts": counts}

    yield Probe(args(start - EDGE))
    row.refresh_from_db()
    assert (row.next_run_at, row.last_run_at) == (start, None)
    yield Probe(args(start), row, attributes={"next_run_at": end, "last_run_at": start})
    yield Probe(args(start))  # A repeated non-forced claim must not run twice.
    yield Probe(args(start + EDGE))
    yield Probe(args(end - EDGE, force=True), row,
                attributes={"next_run_at": end, "last_run_at": end - EDGE})
    row.refresh_from_db()
    assert (row.next_run_at, row.last_run_at) == (end, end - EDGE)

    row.is_active = False
    row.save(update_fields=["is_active"])
    yield Probe(args(end, force=True))
    row.is_active = True
    row.save(update_fields=["is_active"])
    modules = world.space.enabled_modules
    world.space.enabled_modules = [key for key in modules if key != "reports"]
    world.space.save(update_fields=["enabled_modules"])
    next_day = end + timedelta(days=1)
    yield Probe(args(end))
    row.refresh_from_db()
    assert (row.next_run_at, row.last_run_at) == (next_day, end - EDGE)
    assert counts == {"delivered": 0, "failed": 0, "skipped": 1}
    world.space.enabled_modules = modules
    world.space.save(update_fields=["enabled_modules"])
    # The skipped occurrence advances once, so restoring the module cannot replay it.
    yield Probe(args(end))
    yield Probe(args(next_day - EDGE))
    yield Probe(args(next_day), row, attributes={"next_run_at": next_day + timedelta(days=1), "last_run_at": next_day})
    row.refresh_from_db()
    assert (row.next_run_at, row.last_run_at) == (next_day + timedelta(days=1), next_day)
    assert Schedule.objects.filter(pk=other.pk).values().get() == other_snapshot
    assert Schedule.objects.filter(makerspace=world.space).count() == 1
    assert counts == {"delivered": 0, "failed": 0, "skipped": 1}
    assert audit_count(world) == before + 1
    assert AuditLog.objects.get(makerspace=world.space, action="report_schedule.skipped").meta == {
        "schedule_id": row.pk, "reason": "module_disabled:reports",
    }


CASES = {operation: point_adapter(operation, witnesses) for operation, witnesses in (
    (key("events.credentials.workflow", "current"), current_credential),
    (key("operations.report_schedule_services", "_claim"), report_claim),
)}
DATABASE_CASES = set(CASES)
