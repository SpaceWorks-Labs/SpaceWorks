"""Round 30 shard 05 (decisions 627, 760, 898, 1012): Beat references of EVENTS tasks that are not census operations themselves.

Two reviewed shapes, both re-checked from the current source every run (a body edit that adds a clock or drops a call turns the row red):

* ``credited`` - a clock-free orchestrator. The Beat name must resolve to exactly the task function, the function must be a task whose body names no clock, every listed TARGET must be a registered
  proof (``registry.CASES``) or a re-derived non-temporal exemption (``BEHAVIOR_EXEMPTIONS``: clock only recorded, premise re-verified each collection) AND still be named in the body, and every listed NON-TIME callee must not be a census operation. The temporal decision lives in the targets (FIX-756: credit only through credited targets).
* ``forwarder`` - the three ``tasks_cloud`` tasks that forward ``limit`` to the injected ``EventCloudRuntime`` callback: run for real against a recording runtime (limit forwarded unchanged, result returned,
  the clock never read, ``free`` profile and out-of-range limits refused).
"""

from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


_E = "apps.events."


def credited(task, targets=(), nontime=(), proved=(), today=False, helpers=()):
    """``proved``: (module, attr) callees the row's own case proves (not census operations, so no registry key); ``today``: the donation tasks' local-date variable."""
    module, name = task.rsplit(".", 1)
    function_key = module.replace(".", "/") + ".py::" + name

    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        from tests.census.adapters import d04_credit_guard as guard
        from tests.census.adapters import d04_delegation as delegation
        from tests.census.round11_r15b_world_census_D04 import _body_names
        assert delegation.beat_function(task) == function_key, task
        path = function_key.split("::")[0]
        function = delegation.top_level_function(delegation.tree_of(path), name)
        assert delegation.is_task(function), function_key
        reads = guard.clock_reads(function, allow={"today"} if today else frozenset())
        assert not reads, (function_key, reads)
        names = set(_body_names(function_key))
        operations = {operation.key for operation in registry.census()[0]}
        for helper in helpers:  # a same-module function the task body calls; its callees are held to the same rules
            assert helper in names, (task, helper)
            found = delegation.top_level_function(delegation.tree_of(path), helper)
            assert not guard.clock_reads(found, allow=frozenset()), (task, helper)
            names |= set(_body_names(path + "::" + helper))
        target_keys = set()
        for target in targets:
            module_path, attr = target.split(":")
            target_key = "apps/" + module_path.replace(".", "/") + ".py::" + attr
            target_keys.add(target_key)
            assert (target_key in registry.CASES or target_key in registry.BEHAVIOR_EXEMPTIONS) and attr.split(".")[-1] in names, (task, target_key)
        for callee_module, attr in nontime:
            assert callee_module.replace(".", "/") + ".py::" + attr not in operations and attr in names, (task, attr)
        for callee_module, attr in proved:
            assert attr in names, (task, attr)
        unlisted = guard.unlisted_callees(function_key, operations, target_keys)
        for helper in helpers:
            unlisted |= guard.unlisted_callees(path + "::" + helper, operations, target_keys)
        assert not unlisted, (task, "census-operation callees the targets do not cover", unlisted)
        if today:
            problem = guard.today_source_problem(function, {t.split(":")[1].split(".")[-1] for t in targets} | {a for _, a in nontime})
            assert problem is None, (task, problem)
    return run


def forwarder(task_name, attr, extra=None):
    def run(scenario, patch):
        from django.conf import settings
        from django.utils import timezone
        from apps.events import cloud_runtime, tasks_cloud
        from apps.operations.cloud_jobs.contracts import JobsUnavailable
        calls, clock = [], []

        def callback(label):
            return lambda **kwargs: calls.append((label, kwargs)) or {"done": label}
        patch.setattr(cloud_runtime, "_runtime", cloud_runtime.EventCloudRuntime(
            asset_lifecycle=callback("asset_lifecycle"), programme_receipts=callback("programme_receipts"), stage_file_retention=callback("stage_file_retention")))
        patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full", raising=False)
        patch.setattr(timezone, "now", lambda: clock.append(1) or scenario.now)
        task = getattr(tasks_cloud, task_name)
        assert task(limit=7) == {"done": attr} and calls == [(attr, {"limit": 7, **(extra or {})})] and clock == [], task_name
        for bad in (0, 101):
            with pytest.raises(ValueError):
                task(limit=bad)
        patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "free", raising=False)
        with pytest.raises(JobsUnavailable):
            task(limit=7)
        assert len(calls) == 1 and clock == [], task_name
    return run


def order_reminder(invoke, scenario, patch):
    """``reminders_payments.remind``: the clock only stamps ``reminded_at``; eligibility by age is ``due_reminders``' (proven)."""
    from apps.events import reminders_payments as module

    stamped, filters = [], []
    order = NS(pk=1, makerspace_id=1, makerspace=NS(refresh_from_db=lambda: None), event=NS(), series=None, series_id=None)
    rows = NS(filter=lambda **given: filters.append(given) or NS(update=lambda **values: stamped.append(values["reminded_at"]) or 1))
    patch.setattr(module, "EventOrder", NS(Status=module.EventOrder.Status, objects=NS(
        select_related=lambda *names: NS(filter=lambda **given: NS(first=lambda: order)), filter=rows.filter)))
    patch.setattr(module, "transaction", NS(atomic=nullcontext))
    patch.setattr("apps.core.lock_order.lock_makerspaces", lambda ids, **kwargs: None)
    patch.setattr("apps.makerspaces.platform.feature_enabled", lambda space, key: True)
    patch.setattr("apps.events.notice_admission.run_admitted", lambda target, action: action())
    end = scenario.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert invoke(1) is True and stamped[-1] == at, (scenario.name, at)
    assert all(given["reminded_at__isnull"] is True for given in filters), "an order is reminded once"


_R = "events.reminders_payments:"
_ASSET = "events.submissions."
CASES = {
    key("events.reminders_payments", "remind"): callable_case(key("events.reminders_payments", "remind"), order_reminder),
    "beat::" + _E + "approval_digest.send_approval_digests_task": credited(_E + "approval_digest.send_approval_digests_task", ("events.approval_digest:send_for_space",)),
    "beat::" + _E + "certificates.tasks.resume_batches": credited(_E + "certificates.tasks.resume_batches", (), ((_E + "certificates.tasks", "process_batch"), (_E + "certificates.tasks", "dispatch_batch"))),
    "beat::" + _E + "reminders_payments.sweep_order_checkouts_task": credited(
        _E + "reminders_payments.sweep_order_checkouts_task", (_R + "due_expiries", _R + "expire", _R + "due_reminders", "events.pay_window:due", "events.pay_window:expire"),
        nontime=((_E + "reminders_payments", "remind"),)),  # it only stamps the time it is given
    "beat::" + _E + "staged_forms.tasks.reconcile_stage_forms_task": credited(_E + "staged_forms.tasks.reconcile_stage_forms_task", ("events.staged_forms.tasks:reconcile_event",)),
    "beat::" + _E + "staged_forms.tasks.sweep_stage_file_retention_task": credited(_E + "staged_forms.tasks.sweep_stage_file_retention_task", ("events.staged_forms.retention:sweep",)),
    "beat::" + _E + "submissions.integrity_jobs.sweep_integrity_checks_task": credited(_E + "submissions.integrity_jobs.sweep_integrity_checks_task", (_ASSET + "integrity_jobs:sweep_space",)),
    "beat::" + _E + "submissions.storage_reconcile.reconcile_event_storage_task": credited(
        _E + "submissions.storage_reconcile.reconcile_event_storage_task", (), ((_E + "submissions.storage_reconcile", "reconcile_event"),)),
    "beat::" + _E + "tasks.extend_event_series_task": credited(
        _E + "tasks.extend_event_series_task", (), nontime=((_E + "tasks", "extend_published_series"),)),  # its clock is in _extend_series
    "beat::" + _E + "tasks_assets.reconcile_asset_obligations_task": credited(_E + "tasks_assets.reconcile_asset_obligations_task", (_ASSET + "obligations:sweep",)),
    "beat::" + _E + "tasks_cloud.cleanup_print_jobs_task": credited(_E + "tasks_cloud.cleanup_print_jobs_task", ("events.certificates.print_cleanup:cleanup_expired",)),
    "beat::" + _E + "tasks_cloud.cleanup_programme_receipts_task": forwarder("cleanup_programme_receipts_task", "programme_receipts", {"retention_days": 30}),
    "beat::" + _E + "tasks_cloud.process_asset_work_task": credited(_E + "tasks_cloud.process_asset_work_task", (_ASSET + "cleanup_schedule:due_work_ids", _ASSET + "asset_jobs:AssetJob.run", _ASSET + "retention_jobs:cleanup_asset")),
    "beat::" + _E + "tasks_cloud.sweep_asset_lifecycle_task": forwarder("sweep_asset_lifecycle_task", "asset_lifecycle"),
    "beat::" + _E + "tasks_cloud.sweep_stage_file_retention_task": forwarder("sweep_stage_file_retention_task", "stage_file_retention"),
    "beat::" + _E + "tasks_contributions.sweep_contributor_maintenance_task": credited(_E + "tasks_contributions.sweep_contributor_maintenance_task", ("events.tasks_contributions:maintain_tenant",)),
    "beat::" + _E + "tasks_id_cards.reconcile_event_id_cards_task": credited(
        _E + "tasks_id_cards.reconcile_event_id_cards_task", ("events.id_cards:reconcile_due",), ((_E + "id_cards", "reconcile_event"),)),
    "beat::" + _E + "tasks_programme.sweep_admission_deadlines_task": credited(
        _E + "tasks_programme.sweep_admission_deadlines_task", ("events.hackathons.admission_maintenance:expire_due", "events.hackathons.admission_maintenance:freeze_closed_applications"),
        ((_E + "hackathons.admission_maintenance", "resume_waitlist"),)),
    "beat::" + _E + "tasks_recovery.sweep_judging_notices_task": credited(_E + "tasks_recovery.sweep_judging_notices_task", (), ((_E + "judging.lifecycle", "sweep_notices"),)),
    "beat::" + _E + "tasks_recovery.sweep_print_cleanup_task": credited(
        _E + "tasks_recovery.sweep_print_cleanup_task", ("events.certificates.print_cleanup:cleanup_expired", "events.certificates.print_custody:sweep")),
}
DATABASE_CASES = {"beat::" + _E + "tasks_cloud." + name for name in ("cleanup_programme_receipts_task", "sweep_asset_lifecycle_task", "sweep_stage_file_retention_task")}

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/reminders_payments.py::remind",  # it only stamps the time it is given
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
