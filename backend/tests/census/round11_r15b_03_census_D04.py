"""Round 15 lane B shard 03 (decisions 760, 898): clock-free Celery forwarders / orchestrators (reviewed ``thin`` / ``composite`` / ``composite_beat`` adapters).

* ``operations.cloud_jobs.maintenance.{refresh_storage, sample_storage, cleanup_staging}`` forward constants to ``_run`` (a monotonic-deadline loop that is not a census operation;
  the file name has no ``task`` so the family never scanned them); their Beat entries are credited through these rows
* ``operations.tasks_platform_overview.compute_platform_overview_task``  ``compute_and_store(window_from_args(preset, start, end), flag)`` - neither callee is a census operation
* ``beat::apps.shop.tasks.sweep_shop_task``  not a census operation itself (no clock); it only runs the three id selectors ``due_lapses`` / ``missed_settlements`` / ``due_reminders``
  (proven or non-time) and, per id, ``lapse`` / ``settle_paid_order`` / ``remind`` (proven or non-time); with every selector empty it returns 0
"""
from tests.census.round11_r15b_world_census_D04 import composite, composite_beat, thin

_M = "apps/operations/cloud_jobs/maintenance.py::"
_S = "apps/shop/tasks.py::"
CASES = {
    **{_M + name: thin(_M + name) for name in ("refresh_storage", "sample_storage", "cleanup_staging")},
    "apps/operations/tasks_platform_overview.py::compute_platform_overview_task": composite(
        "apps/operations/tasks_platform_overview.py::compute_platform_overview_task",
        (("apps.operations.platform_overview_cache", "window_from_args", None),
         ("apps.operations.platform_overview_cache", "compute_and_store", None)),
        args=("preset", "2024-01-01", "2024-01-31", False), expect=lambda result: result is None),
    "beat::apps.shop.tasks.sweep_shop_task": composite_beat(
        "apps.shop.tasks.sweep_shop_task", _S + "sweep_shop_task",
        (("apps.shop.tasks", "due_lapses", _S + "due_lapses"),
         ("apps.shop.tasks", "missed_settlements", None),
         ("apps.shop.tasks", "due_reminders", _S + "due_reminders")),
        returns=[], expect=lambda result: result == 0),
}
DATABASE_CASES = {"beat::apps.shop.tasks.sweep_shop_task"}
