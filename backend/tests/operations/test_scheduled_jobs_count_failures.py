"""No scheduled job may swallow a row's error for good. No database.

A loop that logs an error and goes on must also count it (`note_failure`, or `keep_going`): the run then ends as
failed, the health view shows the job and the operator's daily notice names it. Without that a job that fails on
every row of every pass reads as healthy. This reads the code of every scheduled task, three calls deep.
"""
import ast
import re
from functools import lru_cache
from pathlib import Path

import pytest

from apps.operations.sweep_isolation import SweepRunFailed, fails_once, note_failure

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ("apps/operations/cloud_jobs/catalog.py", "config/settings_beat.py", "config/settings_beat_extensions.py",
           "config/settings.py", "apps/data_export/apps.py")
TASK = re.compile(r'"(apps\.[a-z0-9_.]+?\.[a-z0-9_]+_task|apps\.[a-z0-9_.]*tasks[a-z0-9_]*\.[a-z0-9_]+)"')
# A handler that is not a failed row, and why.
BENIGN = {
    ("apps.accounts.channel_usage", "flush_usage"),  # another worker renamed the counter first
    ("apps.notifications.browser_firebase_delivery", "sweep_pending"),  # only the cache cursor; see below
}
# Events jobs that must be admitted to read participant fields, and where no admission call is visible in the code:
# they work on files, sizes and receipts, or go through a `ports` boundary chosen at run time. A new one is judged here.
NO_VISIBLE_ADMISSION = {
    "apps.events.submissions.storage_reconcile.reconcile_event_storage_task",
    "apps.events.tasks_assets.reconcile_asset_obligations_task",
    "apps.events.tasks_assets.sweep_asset_deadlines_task",
    "apps.events.tasks_assets.sweep_asset_retention_task",
    "apps.events.tasks_assets.sweep_asset_work_task",
    "apps.events.tasks_cloud.cleanup_print_jobs_task",
    "apps.events.tasks_cloud.cleanup_programme_receipts_task",
    "apps.events.tasks_cloud.process_asset_work_task",
    "apps.events.tasks_cloud.sweep_asset_lifecycle_task",
    "apps.events.tasks_cloud.sweep_stage_file_retention_task",
    "apps.events.tasks_recovery.sweep_judging_notices_task",
    "apps.events.tasks_recovery.sweep_print_cleanup_task",
}
LOG_LEVELS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
ADMISSION = {"run_admitted", "write_boundary", "read_boundary", "admit_capabilities", "boundary_scope",
             "strict_entry", "grant_scope"}


def scheduled_tasks():
    return sorted(set(TASK.findall("".join((ROOT / path).read_text(encoding="utf-8") for path in SOURCES))))


@lru_cache(maxsize=None)
def module(name):
    path = ROOT / (name.replace(".", "/") + ".py")
    if not path.exists():
        path = ROOT / name.replace(".", "/") / "__init__.py"
    if not path.exists():
        return None
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    imports = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join(name.split(".")[:-node.level] + ([base] if base else []))
            if base.startswith("apps."):
                imports.update({alias.asname or alias.name: (base, alias.name) for alias in node.names})
    return functions, imports


def resolve(name, function, depth=0):
    found = module(name)
    if not found:
        return None
    functions, imports = found
    if function in functions:
        return name, function
    if function in imports and depth < 6:
        return resolve(*imports[function], depth + 1)
    return None


def reachable(path, depth):
    start = resolve(*path.rsplit(".", 1))
    assert start, f"scheduled task not found: {path}"
    seen, queue = {start}, [(start, 0)]
    while queue:
        (name, function), level = queue.pop(0)
        functions, imports = module(name)
        node = functions[function]
        yield name, function, node
        if level >= depth:
            continue
        for child in ast.walk(node):
            target = None
            if isinstance(child, ast.Name):
                target = resolve(name, child.id)
            elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id in imports:
                target = resolve(".".join(imports[child.value.id]), child.attr)
            if target and target not in seen:
                seen.add(target)
                queue.append((target, level + 1))


def only_logs(handler):
    """A broad handler whose whole body logs, passes or goes on."""
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    if handler.type is not None and not {getattr(t, "id", "") for t in types} & {"Exception", "BaseException"}:
        return False
    return all(isinstance(line, (ast.Continue, ast.Pass)) or (
        isinstance(line, ast.Expr) and isinstance(line.value, ast.Call)
        and isinstance(line.value.func, ast.Attribute) and line.value.func.attr in LOG_LEVELS
    ) for line in handler.body)


def test_every_scheduled_loop_counts_the_row_it_lost():
    tasks = scheduled_tasks()
    assert len(tasks) > 90
    silent = set()
    for path in tasks:
        for name, function, node in reachable(path, 3):
            for loop in (n for n in ast.walk(node) if isinstance(n, (ast.For, ast.While))):
                for attempt in (n for n in ast.walk(loop) if isinstance(n, ast.Try)):
                    silent.update((name, function) for handler in attempt.handlers if only_logs(handler))
    assert silent - BENIGN == set()


def test_a_new_events_job_says_how_it_is_admitted():
    unseen = set()
    for path in scheduled_tasks():
        if not path.startswith(("apps.events.", "apps.event_")):
            continue
        names = {getattr(n, "id", None) or getattr(n, "attr", None)
                 for _, _, node in reachable(path, 4) for n in ast.walk(node)}
        if not names & ADMISSION:
            unseen.add(path)
    assert unseen == NO_VISIBLE_ADMISSION


def test_each_loop_has_its_own_label():
    """One daily report per label and error type: two loops under one label would lose one of them."""
    labels = [label for source in (ROOT / "apps").rglob("*.py")
              for label in re.findall(r'(?:note_failure|keep_going)\("([^"]+)"', source.read_text(encoding="utf-8-sig"))]
    assert len(labels) > 40
    assert {label for label in labels if labels.count(label) > 1} == set()


def test_one_counted_row_ends_the_run_as_failed():
    note_failure("events.outside_a_run", RuntimeError())  # no run to fail
    with pytest.raises(SweepRunFailed, match="^failed=1 job=events.card first_error=KeyError$"):
        with fails_once():
            note_failure("events.card", KeyError("private"))
