"""Round 24B shard 05 (decisions 627, 760, 996): machine queue ETA and job-flow clocks.

* ``service_queue_eta._now``                 the single clock read of a snapshot is the call instant
* ``service_queue_eta._TenantSnapshot._locked_out``  an overdue blocking schedule locks a machine from the space's LOCAL date (``next_due <= today``): a schedule due the
                                             day after the scenario day starts blocking at the New York midnight, never the UTC one
* ``service_queue_eta._on_the_calendar``     a job whose estimated start is STRICTLY before the snapshot instant keeps it (``started``); an estimate equal to ``now`` is pushed
                                             through the opening hours like an unstarted job
* ``job_sweeps._remind_quote``               ``quote_reminded_at`` is the call instant (claimed once)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, fill, freeze, key, mk_world, reread, stamps

ZONE = "America/New_York"


def now_clock(invoke, case, patch):
    end, probes = edges(case)
    for at in probes:
        freeze(patch, at)
        assert invoke() == at, (case.name, at)


def locked_out(invoke, case, patch):
    from apps.machines import lockout_batch
    end, probes = edges(case)
    patch.setattr(lockout_batch, "lockout_active", lambda space: True)
    patch.setattr(lockout_batch, "meters_active", lambda space: False)
    patch.setattr("apps.machines.tagout.tagout_active", lambda space: False)
    due = (case.date + timedelta(days=1)).isoformat()
    schedule = {"trigger": "days", "next_due": due, "job_count": None, "usage_hours": None, "hours": "0", "jobs": 0}
    rows = [(5, 1, 1, 1, None, 1, "slug", None, 0, ZONE, 0, [schedule], "live", [], [], False)]
    for at, blocked in zip(probes, (False, True, True), strict=True):
        assert (5 in invoke(rows, at)) is blocked, (case.name, at, "next_due <= local today")


def on_calendar(invoke, case, patch):
    end, probes = edges(case)
    always = {"weekly": {day: [{"start": "00:00", "end": "24:00"}] for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}, "exceptions": {}}
    job = NS(scope="scope")
    tenant = NS(calendar=NS(opening_hours=always, timezone=ZONE), timeline=NS(scopes={"scope": NS(group=(1, 9))}), attended={9})
    for now in probes:
        for estimate, started in ((now - timedelta(microseconds=1), True), (now, False)):
            payload = {"calculated_at": now, "estimated_start_at": estimate, "estimated_finish_at": estimate, "start_in_minutes": 60,
                       "finish_in_minutes": 120, "confidence": "high"}
            got = invoke(tenant, job, payload)
            want = estimate if started else now + timedelta(minutes=60)
            assert got["estimated_start_at"] == want, (case.name, now, estimate, started)
            assert got["estimated_finish_at"] == now + timedelta(minutes=120), (case.name, now)


def quoted(case, end):
    from apps.machines.models import MachineServiceRequest, MachineType, ServiceQueue
    world = mk_world(case)
    kind = fill(MachineType, world.ctx, makerspace=world.space, name="Census type")
    queue = fill(ServiceQueue, world.ctx, makerspace=world.space, name="Census queue", machine_type=kind)
    return fill(MachineServiceRequest, world.ctx, makerspace=world.space, queue=queue, status="quoted", member=world.member)


def _quiet(case, patch):
    patch.setattr("apps.machines.notifications_job_flow.notify_job", lambda row, event: None)


_ETA, _JS = "machines.service_queue_eta", "machines.job_sweeps"
_REQ = "apps.machines.models.MachineServiceRequest"
CASES = {
    key(_ETA, "_now"): callable_case(key(_ETA, "_now"), now_clock),
    key(_ETA, "_TenantSnapshot._locked_out"): callable_case(key(_ETA, "_TenantSnapshot._locked_out"), locked_out),
    key(_ETA, "_on_the_calendar"): callable_case(key(_ETA, "_on_the_calendar"), on_calendar),
    key(_JS, "_remind_quote"): stamps(key(_JS, "_remind_quote"), quoted, lambda invoke, row, at: invoke(row), reread(_REQ, "quote_reminded_at"), setup=_quiet),
}
DATABASE_CASES = {key(_JS, "_remind_quote")}
