"""Round 32A shard 04 (decisions 627, 760, 1016): hour-of-week cells, the evidence rollup day, certification expiry and the finance month.

* ``reports_j_activity._hours``                      presence occupancy walks REAL elapsed hours (a spring day has no 02:00 cell, a fall day counts 01:00 twice) and clips to
  ``expires_at > start`` / ``started_at < end``; the audit branch buckets by the LOCAL weekday and hour
* ``reports_machine_heatmap.build_machine_usage_heatmap``  a manual entry ends ``started_at + hours`` ELAPSED, then splits into local hour cells
* ``reports_machine_service_v2._consumption``        a consumption row belongs to the LOCAL day of its request's ``completed_at``
* ``reports_r2_devices._adapter_rows``               ``telemetry_samples_dropped`` counts the LOCAL days from ``start`` to the day holding ``end - 1us``
* ``reports_completeness_ops.build_certification_holders``  a grant is ``expired`` exactly when ``expires_at <= now``
* ``reports_revenue_by_plan.build_revenue_by_plan``  money moved is placed in the LOCAL month of its date
* ``serializers_report_schedules.ReportDeliverySerializer.get_download_url``  the link is withheld once ``expires_at <= now``
* ``report_rollups.finalize_evidence_rollups`` / ``satisfy_retention_fence`` / ``cloud_jobs.rollups.chunk``  evidence rollups use the SPACE's local day
  (decision 2082; the world's space is in New York); ``tasks.finalize_report_rollups_task`` forwards each reports-live tenant
"""
from collections import Counter
from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_mm_world_census_D04 import cert_grant, cert_type, clock, machines_world
from tests.census.round11_op_world_census_D04 import presence_session
from tests.census.round11_r10_world_census_D04 import bucketed_case
from tests.census.round11_r26b_world_census_D04 import column_case
from tests.census.round11_r5_world_census_D04 import freeze, make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")


def cells(start, hours):
    """Independent oracle: one cell per REAL elapsed hour from ``start`` (whole local hours), keyed by local (weekday, hour)."""
    found = {}
    for step in range(hours):
        local = (start + step * HOUR).astimezone(NY)
        cell = found.setdefault((local.weekday(), local.hour), [0, 0])
        cell[0] += 1
        cell[1] += 3600
    return found


def presence_hours(invoke, case, patch):
    world = mk_world(case)
    start, end = case.bounds
    freeze(patch, end + 30 * DAY)
    presence_session(world, start, start + 3 * HOUR, ended_at=start + 3 * HOUR)

    def grid(date_range):
        rows = invoke(world.space.pk, presence=True, limit=None, date_range=date_range).records
        return {(row["weekday"], row["hour"]): [row["count"], row["declared_presence_seconds"]] for row in rows}
    assert grid(None) == cells(start, 3), (case.name, grid(None))
    assert grid((start, end)) == cells(start, 3), case.name
    assert grid((start + HOUR, end)) == cells(start + HOUR, 2), case.name  # a window opening mid-session clips the first hours
    assert grid((end, end + DAY)) == {}, case.name  # the window opens after the session is over
    assert grid((start + 3 * HOUR, end)) == {}, case.name  # expires_at == window start is not ``> start``
    assert grid((start - DAY, start)) == {}, case.name  # started_at == window end is not ``< end``


def audit_hours(invoke, case, patch):
    world = mk_world(case)
    start, end = case.bounds
    build = make("apps.audit.models.AuditLog", "created_at", action="census.reported")
    for at in (start - EDGE, start, end - EDGE, end):
        build(NS(space=world.space, ctx=world.ctx), at)
    rows = invoke(world.space.pk, presence=False, limit=None, date_range=(start, end)).records
    expected = Counter({(start.astimezone(NY).weekday(), start.astimezone(NY).hour): 1, ((end - EDGE).astimezone(NY).weekday(), (end - EDGE).astimezone(NY).hour): 1})
    assert Counter({(row["weekday"], row["hour"]): row["count"] for row in rows}) == expected, (case.name, rows)


def heatmap(invoke, case, patch):
    from apps.machines.models import MachineUsageEntry
    w = machines_world(case)
    start = case.bounds[0]
    MachineUsageEntry.objects.create(machine=w.machine, started_at=start, hours=Decimal("3"))
    freeze(patch, case.bounds[1] + 30 * DAY)
    found = Counter()
    for row in invoke(w.space.pk, actor=w.staff).records:
        if row.get("manual_hours"):
            found[(row["weekday"], row["hour"])] += row["manual_hours"]
    assert found == Counter({cell: Decimal(count) for cell, (count, _) in cells(start, 3).items()}), (case.name, found)


def _consumed(tenant, value):
    from apps.machines.models import MachineConsumable, MachineServiceRequest, ServiceQueue, ServiceRequestConsumption
    from tests.census.round11_mm_world_census_D04 import new_machine
    kind, machine = new_machine(tenant.space, "cons")
    pool = fill(MachineConsumable, tenant.ctx, machine=machine, measurement="grams", label="r32a")
    queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, name="r32a " + uuid4().hex[:8], machine_type=kind)
    request = fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=queue, status="completed", completed_at=value)
    return fill(ServiceRequestConsumption, tenant.ctx, service_request=request, machine_consumable=pool, measurement="grams", outcome="completed", quantity=Decimal("1"))


def _consumption_call(invoke, tenant, date_range, grain):
    from apps.machines.role_scope import EXEMPT
    return invoke(tenant.space, EXEMPT, date_range, grain)


def _drop(tenant, at, i):
    from apps.devices.models import AdapterTelemetryDrop
    day = at.astimezone(NY).date()
    row, _ = AdapterTelemetryDrop.objects.get_or_create(makerspace=tenant.space, day=day)
    AdapterTelemetryDrop.objects.filter(pk=row.pk).update(count=row.count + i + 1)
    return row


def _drop_call(invoke, tenant, window, case):
    return invoke(tenant.space, *window)  # actor=None is the trusted internal seam


def _drop_view(rows):
    return {"dropped": dict(rows).get("telemetry_samples_dropped", 0)}


def holders(invoke, case, patch):
    w = machines_world(case)
    start, end = case.bounds
    cert = cert_type(w, name="r32a cert")
    cert_grant(cert, w.membership, granted_at=start - DAY, expires_at=end)
    for at, state in ((end - EDGE, "valid"), (end, "expired"), (end + EDGE, "expired")):
        clock(patch, at)
        rows = [row for row in invoke(w.space.pk, actor=w.staff).records if row["certification"] == "r32a cert"]
        assert [row["state"] for row in rows] == [state], (case.name, at, rows)


def month_of(at):
    return at.astimezone(NY).strftime("%Y-%m")


def revenue_by_plan(invoke, case, patch):
    from apps.payments.models import Payment
    from tests.census.round11_op_world_census_D04 import pending_charge
    world = mk_world(case)
    start, end = case.bounds
    instants = (start - EDGE, start, end - EDGE, end)
    for at in instants:
        payment = pending_charge(world.base)
        Payment.objects.filter(pk=payment.pk).update(status="paid_online", subject_type="makerspace_membership", updated_at=at)

    def months(date_range):
        return Counter({row["period"]: row["payments"] for row in invoke(world.space.pk, date_range=date_range).records})
    assert months(None) == Counter(month_of(at) for at in instants), (case.name, months(None))
    assert months((start, end)) == Counter({month_of(start): 2}), (case.name, months((start, end)))


def download_url(invoke, case, patch):
    from apps.operations import serializers_report_schedules as module
    end = case.bounds[1]
    signed = []

    def sign(object_key, report_date):
        signed.append((object_key, report_date))
        return "https://example.test/" + object_key

    patch.setattr(module, "signed_download_url", sign)
    serializer = module.ReportDeliverySerializer()
    # Created in the last instant of the space's day: UTC is already on the next date.
    delivery = NS(object_key="reports/k.csv", created_at=end - EDGE,
                  expires_at=end, schedule=NS(report_key="census-none", makerspace=case.space()))
    for at, link in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        patch.setattr(timezone, "now", lambda _at=at: _at)
        assert (invoke(serializer, delivery) is not None) is link, (case.name, at)
    assert invoke(serializer, NS(object_key="", expires_at=None, schedule=delivery.schedule)) is None
    delivery.expires_at = None
    assert invoke(serializer, delivery) == "https://example.test/reports/k.csv"
    assert delivery.created_at.date() != case.date
    assert signed == [(delivery.object_key, case.date)] * 2


def _photo(tenant, value):
    from apps.evidence.models import EvidencePhoto
    return fill(EvidencePhoto, tenant.ctx, makerspace=tenant.space, evidence_type="issue", object_key="r32a/" + uuid4().hex, size_bytes=4)


def _day_start(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _rolled(space):
    from apps.operations.models import ReportMetricRollup
    rows = ReportMetricRollup.objects.filter(makerspace=space, metric_key="created_count", revision=1)
    return Counter({row.bucket_start.astimezone(NY).date(): int(row.value) for row in rows})


def evidence_rollup(invoke, case, patch):
    from apps.operations.models import ReportRollupCursor
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    for at in (start - EDGE, start, end - EDGE, end):
        freeze(patch, at)
        _photo(own, at)
    with timezone.override(NY):
        invoke(own.space, through=end)
        assert _rolled(own.space) == Counter({case.date - DAY: 1, case.date: 2}), (case.name, _rolled(own.space))
        assert ReportRollupCursor.objects.get(makerspace=own.space, source_module="evidence_uploads").rolled_through == _day_start(case.date + DAY)


def retention_fence(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    end = case.bounds[1]
    with timezone.override(NY):
        for cutoff, through in ((end - EDGE, case.date), (end, case.date + DAY)):
            cursor = invoke(own.space, cutoff)
            assert cursor.rolled_through == _day_start(through), (case.name, cutoff, cursor.rolled_through)


def rollup_chunk(invoke, case, patch):
    from apps.operations.models import ReportRollupCursor
    from apps.operations.cloud_jobs.contracts import ChunkResult
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    freeze(patch, start + 2 * HOUR)
    _photo(own, start)  # created at local 02:00 / 03:00 of the scenario day
    with timezone.override(NY):
        for now, through in ((end - EDGE, None), (end, case.date + DAY)):
            freeze(patch, now)
            result = invoke(NS(checkpoint={}, limit=1000, check=lambda: None))
            assert isinstance(result, ChunkResult) and result.complete, (case.name, now)
            cursor = ReportRollupCursor.objects.get(makerspace=own.space, source_module="evidence_uploads")
            assert cursor.rolled_through == (None if through is None else _day_start(through)), (case.name, now, cursor.rolled_through)
            assert _rolled(own.space) == (Counter() if through is None else Counter({case.date: 1})), (case.name, now)  # a day is rolled only once it is over


def finalize_task(invoke, case, patch):
    from apps.operations import tasks
    world = mk_world(case)
    for space in (world.space, world.stranger.space):
        space.enabled_modules = sorted(set(space.enabled_modules) | {"reports"})
        space.save(update_fields=["enabled_modules"])
    world.stranger.space.enabled_modules = [name for name in world.stranger.space.enabled_modules if name != "reports"]
    world.stranger.space.save(update_fields=["enabled_modules"])
    seen = []
    failed = []

    def finalize(makerspace):
        seen.append(makerspace.pk)
        raise RuntimeError("rollup failed")

    freeze(patch, case.now)
    patch.setattr(tasks, "finalize_evidence_rollups", finalize)
    patch.setattr(tasks, "record_rollup_failure", lambda space, at: failed.append((space.pk, at)))
    task = tasks.finalize_report_rollups_task
    result = getattr(task, "run", task)()
    assert world.space.pk in seen and world.stranger.space.pk not in seen, (case.name, seen)
    assert [at for space_id, at in failed if space_id == world.space.pk] == [case.now]
    assert result["spaces_failed"] == len(seen)


_H, _A = "operations.reports_j_activity", "operations.reports_r2_devices"
_HOURS = key(_H, "_hours")
_HEAT = key("operations.reports_machine_heatmap", "build_machine_usage_heatmap")
_CONSUMPTION = key("operations.reports_machine_service_v2", "_consumption")
_ADAPTER = key(_A, "_adapter_rows")
_HOLDERS = key("operations.reports_completeness_ops", "build_certification_holders")
_PLAN = key("operations.reports_revenue_by_plan", "build_revenue_by_plan")
_URL = key("operations.serializers_report_schedules", "ReportDeliverySerializer.get_download_url")
_R = "operations.report_rollups"
_FINALIZE, _FENCE = key(_R, "finalize_evidence_rollups"), key(_R, "satisfy_retention_fence")
_CHUNK = key("operations.cloud_jobs.rollups", "chunk")
_TASK = key("operations.tasks", "finalize_report_rollups_task")


def _both_hours(invoke, case, patch):
    presence_hours(invoke, case, patch)
    audit_hours(invoke, case, patch)


CASES = {
    _HOURS: callable_case(_HOURS, _both_hours),
    _HEAT: callable_case(_HEAT, heatmap),
    _CONSUMPTION: bucketed_case(_CONSUMPTION, _consumed, lambda rows: [(row["period"], row["completed_amount"]) for row in rows], call=_consumption_call),
    _ADAPTER: column_case(_ADAPTER, _drop_call, _drop_view, ((_drop, {"dropped": (False, True, True, False)}),), calendar=False, foreign=False),
    _HOLDERS: callable_case(_HOLDERS, holders),
    _PLAN: callable_case(_PLAN, revenue_by_plan),
    _URL: callable_case(_URL, download_url),
    _FINALIZE: callable_case(_FINALIZE, evidence_rollup),
    _FENCE: callable_case(_FENCE, retention_fence),
    _CHUNK: callable_case(_CHUNK, rollup_chunk),
    _TASK: callable_case(_TASK, finalize_task),
}
DATABASE_CASES = set(CASES) - {_URL}
