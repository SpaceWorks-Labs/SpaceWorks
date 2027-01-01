"""Round 32A shard 07 (decisions 627, 760, 1016): the dashboard, the warranty tree, the requests hub, and the scheduler / platform clock hand-offs.

* ``dashboard_counts.build_dashboard``    per tile, at ``end - 1us`` / ``end`` / ``end + 1us``: ``overdue_loans`` (``return_due_at < now`` strict), ``failed_emails`` (``created_at >= now - 7d``
  inclusive), ``maintenance_overdue`` and ``warranty_expiring`` (judged against the space's LOCAL today, so they flip at LOCAL midnight)
* ``dashboard_widgets.build_widgets``     every deferred window ends on the LOCAL today and starts ``default_period - 1`` days earlier
* ``area_overview_care.warranties_tree``  a warranty is ``expired`` once the LOCAL today passes its day and ``expiring_soon`` within 30 local days
* ``requests_hub.listing._collect`` / ``build_hub``  a day-granular deadline is ``overdue`` once it is STRICTLY before the space's LOCAL today (a stand-in source over ledger rows)
* ``cloud_jobs.beat.DatabaseScheduler.tick``   a task is dispatched once ``last_run_at + interval <= now`` (inclusive); a first sighting is stamped, never fired
* ``run_scheduled_tasks.Command._run_pass``    ``--due-only`` runs a task once ``now - last_run_at >= interval`` (inclusive) and stamps the run with ``now``
* ``cloud_jobs.tick_service.run_tick``         a task whose ``next_due_at`` is STRICTLY after now is skipped, one due exactly at now runs
* ``cloud_jobs.reminders.chunk``              the retention phase receives ``now`` and a 3-row limit
* ``platform_problems.run_problem_checks``    ONE ``now`` reaches the scheduler snapshot and every check, and is reported as ``checked_at``
* ``platform_overview.build_platform_overview``  the explicit ``now`` (else the clock) reaches every block and is reported as ``computed_at``; the window is echoed untouched
"""
import time
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_mm_world_census_D04 import machines_world, new_machine
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import loan
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")


def _features(space, *names):
    space.enabled_features = sorted(set(space.enabled_features or []) | set(names))
    space.save(update_fields=["enabled_features"])


def dashboard(invoke, case, patch):
    from apps.integrations.models_email import EmailLog
    from apps.maintenance.models import MaintenanceSchedule
    from apps.warranty.models import Warranty
    own = tenants(mk_world(case))[0]
    _features(own.space, "loans.enabled", "machines.maintenance", "machines.warranty")
    end = case.bounds[1]
    machine = new_machine(own.space, "dash")[1]
    loan(own, end)
    stamp(fill(EmailLog, own.ctx, makerspace=own.space, status="failed"), created_at=end - 7 * DAY)
    fill(MaintenanceSchedule, own.ctx, machine=machine, is_active=True, next_due=case.date + DAY, interval_days=30)  # due from the start of that day
    fill(Warranty, own.ctx, makerspace=own.space, machine=new_machine(own.space, "warr")[1], warranty_expires_on=case.date + 31 * DAY)
    expected = {"overdue_loans": (0, 0, 1), "failed_emails": (1, 1, 0), "maintenance_overdue": (0, 1, 1), "warranty_expiring": (0, 1, 1)}
    for index, at in enumerate((end - EDGE, end, end + EDGE)):
        freeze(patch, at)
        counts = invoke(own.space)
        for tile, wanted in expected.items():
            assert counts[tile] == wanted[index], (case.name, at, tile, counts[tile], counts["failed_areas"])


def widgets(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    end = case.bounds[1]
    for at, today in ((end - EDGE, case.date), (end, case.date + DAY)):
        freeze(patch, at)
        found = invoke(own.actor, own.space)
        assert found, case.name
        for widget in found:
            meta = widget["data"]["meta"]
            assert meta["end"] == today.isoformat(), (case.name, at, widget["key"], meta)
            assert meta["start"] == (today - (widget["default_period"] - 1) * DAY).isoformat(), (case.name, at, widget["key"], meta)


def _walk(node):
    yield from node.items
    for child in node.children.values():
        yield from _walk(child)


def warranties(invoke, case, patch):
    from apps.warranty.models import Warranty
    w = machines_world(case, "warr")
    _features(w.space, "machines.warranty")
    first, second = w.machine, new_machine(w.space, "warr2")[1]
    fill(Warranty, None, makerspace=w.space, machine=first, warranty_expires_on=case.date)
    fill(Warranty, None, makerspace=w.space, machine=second, warranty_expires_on=case.date + 31 * DAY)
    end = case.bounds[1]
    for at, wanted in ((end - EDGE, ("expiring_soon", "active")), (end, ("expired", "expiring_soon"))):
        freeze(patch, at)
        items = {row["id"]: row["status"] for row in _walk(invoke(w.staff, w.space, areas=["machines"]).root)}
        assert (items[first.pk], items[second.pk]) == wanted, (case.name, at, items)


def _ledger_source(space_rows):
    from apps.operations.requests_hub.registry import Source

    def project(obj, now):
        return {"type": "r32a", "area": "finance", "id": str(obj.pk), "title": "r32a", "subtitle": "", "status": obj.kind,
                "created_at": obj.created_at, "due_at": obj.entry_date, "overdue": False, "requester": None, "assignee": None,
                "quick_actions": []}
    return Source(key="r32a", area="finance", statuses=("receipt", "expense"), available=lambda actor, space: True,
                  queryset=lambda actor, space, now: space_rows(space), project=project, due="entry_date", due_is_date=True,
                  status_field="kind", search=("description",))


def _hub_world(case):
    from apps.payments.models_ledger_entries import LedgerEntry
    own = tenants(mk_world(case))[0]
    for offset in (-1, 0, 1):
        fill(LedgerEntry, own.ctx, makerspace=own.space, kind="expense", domain="general", category="other_expense", method="cash", account="cash",
             amount=Decimal(1), currency="usd", entry_date=case.date + offset * DAY, description="r32a")
    return own, _ledger_source(lambda space: LedgerEntry.objects.filter(makerspace=space))


def hub(invoke, case, patch):
    own, source = _hub_world(case)
    end = case.bounds[1]
    for at, late in ((end - EDGE, 1), (end, 2)):  # D-1 is late on local day D; D is late once the local day is D + 1
        found = invoke(own.actor, own.space, [source], {"overdue": "1"}, now=at)
        assert found["count"] == late and sorted(row["overdue"] for row in found["results"]) == [True] * late, (case.name, at, found["count"])
        everything = invoke(own.actor, own.space, [source], {}, now=at)
        flags = {row["due_at"]: row["overdue"] for row in everything["results"]}
        assert flags == {case.date - DAY: True, case.date: late == 2, case.date + DAY: False}, (case.name, at, flags)


def hub_collect(invoke, case, patch):
    from apps.operations.requests_hub.listing import HubParams
    own, source = _hub_world(case)
    end = case.bounds[1]
    for at, late in ((end - EDGE, 1), (end, 2)):
        params = HubParams({"overdue": "1"}, ["r32a"])
        params.today = at.astimezone(NY).date()
        found = []
        pending, matching = invoke(source, own.actor, own.space, params, 0, at, False, found)
        assert (pending, matching, len(found)) == (3, late, late), (case.name, at, pending, matching)
        assert all(row["overdue"] for row in found), (case.name, at)
        params = HubParams({}, ["r32a"])
        params.today = at.astimezone(NY).date()
        found = []
        invoke(source, own.actor, own.space, params, 0, at, False, found)
        assert {row["due_at"]: row["overdue"] for row in found} == {case.date - DAY: True, case.date: late == 2, case.date + DAY: False}, (case.name, at)


def beat_tick(invoke, case, patch):
    from celery import current_app
    from celery.schedules import schedule
    from django.conf import settings
    from apps.operations.cloud_jobs import beat, diagnostics
    from apps.operations.models_scheduling import PeriodicTaskRun
    from apps.operations.cloud_jobs.beat import DatabaseScheduler
    dispatched = []
    task = NS(key="r32a-task", minutes=5, resolve=lambda: NS(apply_async=lambda: dispatched.append(1)))
    every = schedule(run_every=timedelta(minutes=5), nowfun=lambda: case.now)
    patch.setattr(settings, "CELERY_BEAT_SCHEDULE", {task.key: {"schedule": every}}, raising=False)
    patch.setattr(beat, "periodic_catalog", lambda: [task])
    patch.setattr(diagnostics, "scheduler_heartbeat", lambda *args: None)
    freeze(patch, case.now)
    scheduler = object.__new__(DatabaseScheduler)
    scheduler.app, scheduler._leader_context, scheduler._leader = current_app._get_current_object(), object(), NS(check=lambda: None)
    assert invoke(scheduler) == 60 and dispatched == []  # a first sighting is stamped now and never fires
    assert PeriodicTaskRun.objects.get(name=task.key).last_run_at == case.now
    interval = timedelta(minutes=5)
    for last, fires in ((case.now - interval - EDGE, True), (case.now - interval, True), (case.now - interval + EDGE, False)):
        PeriodicTaskRun.objects.filter(name=task.key).update(last_run_at=last)
        dispatched.clear()
        invoke(scheduler)
        row = PeriodicTaskRun.objects.get(name=task.key)
        assert (len(dispatched) == 1, row.last_run_at == (case.now if fires else last)) == (fires, True), (case.name, last, dispatched)


def run_pass(invoke, case, patch):
    from apps.operations.cloud_jobs import diagnostics
    from apps.operations.management.commands import run_scheduled_tasks as module
    from apps.operations.models_scheduling import PeriodicTaskRun
    ran = []
    patch.setattr(module, "SCHEDULED_TASKS", (("r32a", "census.nowhere.task", 5),))
    patch.setattr(module, "periodic_catalog", lambda: [NS(key="r32a", heavy=False)])
    patch.setattr(module, "_import_task", lambda path: lambda **options: ran.append(1))
    patch.setattr(module, "full_progress", NS(begin=lambda task, lock: None, end=lambda *args, **kwargs: None))
    patch.setattr(module, "require_success", lambda result: None)
    patch.setattr(diagnostics, "scheduler_heartbeat", lambda *args: None)
    patch.setattr(diagnostics, "scheduler_completed", lambda *args, **kwargs: None)
    freeze(patch, case.now)
    command = module.Command(stdout=StringIO(), stderr=StringIO())
    options = {"lane": "scheduler", "loop": False, "task": None, "dry_run": False, "batch_size": None, "due_only": True}
    interval = timedelta(minutes=5)
    for last, runs in ((case.now - interval - EDGE, True), (case.now - interval, True), (case.now - interval + EDGE, False)):
        PeriodicTaskRun.objects.update_or_create(name="r32a", defaults={"last_run_at": last})
        ran.clear()
        invoke(command, options, None)
        stamped = PeriodicTaskRun.objects.get(name="r32a").last_run_at
        assert (bool(ran), stamped == (case.now if runs else last)) == (runs, True), (case.name, last, ran)
    PeriodicTaskRun.objects.filter(name="r32a").update(last_run_at=case.now)
    ran.clear()
    invoke(command, {**options, "due_only": False}, None)
    assert ran == [1], case.name  # without --due-only every selected task runs


def tick(invoke, case, patch):
    from dataclasses import replace
    from django.conf import settings
    from apps.operations.cloud_jobs import contracts, journal, tick_service
    from apps.operations.cloud_jobs.catalog import periodic_catalog
    from apps.operations.cloud_jobs.contracts import ChunkResult
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "free", raising=False)
    patch.setattr(contracts, "_admission", lambda: None)
    critical = replace(periodic_catalog()[0], critical=True)
    patch.setattr(tick_service, "periodic_catalog", lambda: (critical,))
    calls = []
    patch.setitem(contracts._chunks, critical.key, lambda context: calls.append(1) or ChunkResult(True))
    payload, status = invoke()
    assert status == 200 and calls == [1], (case.name, payload)
    due = journal.prepare((critical,))[critical.key].next_due_at
    for at, runs in ((due - EDGE, 0), (due, 1)):
        freeze(patch, at)
        before = len(calls)
        invoke()
        assert len(calls) - before == runs, (case.name, at, calls)


def reminders_chunk(invoke, case, patch):
    from apps.integrations import broadcasts_worker
    from apps.notifications import retention
    from apps.operations import reminder_registry, reminder_sweeper
    from apps.operations.cloud_jobs.contracts import ChunkContext, ChunkResult
    seen = {}

    def retained(*, now, limit):
        seen["retention"] = (now, limit)
        return ChunkResult(True, {}, 1)
    patch.setattr(reminder_registry, "registered_sources", lambda: [NS(key="r32a-source")])
    patch.setattr(retention, "run_notification_retention", retained)
    patch.setattr(broadcasts_worker, "resume_broadcasts", lambda: ChunkResult(True, {}, 1))
    patch.setattr(reminder_sweeper, "run_reminder_sweep", lambda **kwargs: ChunkResult(True, {}, 1))
    freeze(patch, case.now)
    result = invoke(ChunkContext(time.monotonic() + 20, lambda: None, {}, "r32a", 1, 10))
    assert seen["retention"] == (case.now, 3) and result.complete, (case.name, seen, result)


def problem_checks(invoke, case, patch):
    from apps.operations import platform_problems as module
    seen = []
    checks = [NS(key=name, scope="deployment", evaluate=lambda data, now, _n=name: seen.append((_n, data, now)) or []) for name in ("backup", "offsite", "scheduler")]
    patch.setattr(module, "PROBLEM_CHECKS", checks)
    patch.setattr(module, "backup_snapshot", lambda: "backup-data")
    patch.setattr(module, "offsite_snapshot", lambda ids: "offsite-data")
    patch.setattr(module, "scheduler_snapshot", lambda now: ("scheduler-data", now))
    freeze(patch, case.now)
    found = invoke()
    assert found["checked_at"] == case.now and found["status"] == "ok", (case.name, found)
    assert [(name, now) for name, _, now in seen] == [(name, case.now) for name in ("backup", "offsite", "scheduler")], (case.name, seen)
    assert seen[2][1] == ("scheduler-data", case.now), (case.name, seen[2])


def overview(invoke, case, patch):
    from apps.operations import platform_overview as module
    from apps.operations.platform_overview_window import OverviewWindow
    seen = []
    patch.setattr(module, "BLOCKS", [NS(key="r32a")])
    patch.setattr(module, "select_spaces", lambda include_excluded: ([], []))
    patch.setattr(module, "build_block", lambda block, spaces, window, now: seen.append((window, now)) or (None, {"key": block.key}))
    patch.setattr(module, "money_section", lambda spaces, window: None)
    patch.setattr(module, "module_matrix", lambda spaces: [])
    window = OverviewWindow("custom", case.bounds[0], case.bounds[1])
    explicit = invoke(window, now=case.now)
    assert explicit["computed_at"] == case.now and seen == [(window, case.now)], (case.name, seen)
    assert (explicit["window"]["starts_at"], explicit["window"]["ends_at"]) == (case.bounds[0], case.bounds[1])
    clock = case.now + HOUR
    freeze(patch, clock)
    seen.clear()
    assert invoke(window)["computed_at"] == clock and seen == [(window, clock)], case.name


_O = "operations."
CASES = {
    key(_O + "dashboard_counts", "build_dashboard"): callable_case(key(_O + "dashboard_counts", "build_dashboard"), dashboard),
    key(_O + "dashboard_widgets", "build_widgets"): callable_case(key(_O + "dashboard_widgets", "build_widgets"), widgets),
    key(_O + "area_overview_care", "warranties_tree"): callable_case(key(_O + "area_overview_care", "warranties_tree"), warranties),
    key(_O + "requests_hub.listing", "build_hub"): callable_case(key(_O + "requests_hub.listing", "build_hub"), hub),
    key(_O + "requests_hub.listing", "_collect"): callable_case(key(_O + "requests_hub.listing", "_collect"), hub_collect),
    key(_O + "cloud_jobs.beat", "DatabaseScheduler.tick"): callable_case(key(_O + "cloud_jobs.beat", "DatabaseScheduler.tick"), beat_tick),
    key(_O + "management.commands.run_scheduled_tasks", "Command._run_pass"): callable_case(key(_O + "management.commands.run_scheduled_tasks", "Command._run_pass"), run_pass),
    key(_O + "cloud_jobs.tick_service", "run_tick"): callable_case(key(_O + "cloud_jobs.tick_service", "run_tick"), tick),
    key(_O + "cloud_jobs.reminders", "chunk"): callable_case(key(_O + "cloud_jobs.reminders", "chunk"), reminders_chunk),
    key(_O + "platform_problems", "run_problem_checks"): callable_case(key(_O + "platform_problems", "run_problem_checks"), problem_checks),
    key(_O + "platform_overview", "build_platform_overview"): callable_case(key(_O + "platform_overview", "build_platform_overview"), overview),
}
_TICK = key(_O + "cloud_jobs.tick_service", "run_tick")
TRANSACTIONAL_CASES = {_TICK}
DATABASE_CASES = set(CASES) - {_TICK, key(_O + "cloud_jobs.reminders", "chunk"), key(_O + "platform_overview", "build_platform_overview")}
