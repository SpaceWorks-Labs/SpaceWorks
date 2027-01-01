"""Names that stay while files move must still lead to code, and the source gate must still read every view.

A periodic task keeps its Celery name, and several schedulers import the module from that name. The source
gate must find every routed view wherever it lives. Both break only at run time, or not at all, unless a
test asks. Needs no database.
"""
import inspect
from importlib import import_module
from pathlib import Path
from unittest.mock import MagicMock

from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver

from apps.operations.cloud_jobs import work_adapters
from apps.operations.cloud_jobs.catalog import PeriodicTask, all_declarations, legacy_schedule
from apps.operations.cloud_jobs.work import WORK
from apps.operations.management.commands import run_scheduled_tasks
from apps.tenant_migration import source_gate_route_guards
from config import settings_beat

APPS = Path(settings.BASE_DIR).resolve() / "apps"


def _wrong(named, resolve):
    """`named` is (where, task name) pairs; the pairs whose name no longer leads to the task of that name."""
    wrong = []
    for where, name in named:
        try:
            found = resolve(name)
        except (ImportError, AttributeError) as error:
            wrong.append(f"{where}: {name}: {type(error).__name__}")
            continue
        if not callable(found) or getattr(found, "name", None) != name:
            wrong.append(f"{where}: {name}: resolves to {getattr(found, 'name', found)!r}")
    return sorted(wrong)


def _by_name(name):
    return PeriodicTask("guard", name, 1).resolve()


def test_every_periodic_and_work_task_resolves_under_its_name():
    named = [(f"catalog {task.key}", task.path) for task in all_declarations()]
    named += [(f"work {work.key}", work.task) for work in WORK]
    assert len(named) > 60
    assert _wrong(named, _by_name) == []


def test_every_beat_entry_resolves_under_its_name():
    entries = {**settings_beat.CELERY_BEAT_SCHEDULE, **settings.CELERY_BEAT_SCHEDULE}
    assert len(entries) > 30
    assert _wrong([(f"beat {key}", entry["task"]) for key, entry in entries.items()], _by_name) == []


def test_the_scheduled_tasks_command_imports_every_task_it_lists():
    named = [(f"command {key}", path) for key, path, _minutes in (*legacy_schedule(), *run_scheduled_tasks.SCHEDULED_TASKS)]
    assert named
    assert _wrong(named, run_scheduled_tasks._import_task) == []


def test_persisted_work_imports_its_task(monkeypatch):
    """`work_adapters.execute` imports by name on its own; run it with no rows so only the import happens."""
    monkeypatch.setattr(work_adapters, "candidates", lambda key: MagicMock())
    monkeypatch.setattr(work_adapters.bounded, "page", lambda rows, label, **_more: [])
    for work in WORK:
        assert work_adapters.execute(work.key, limit=1, fence=lambda: None) == {"failed": 0}, work.key


def _routed(patterns):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _routed(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            callback = pattern.callback
            yield getattr(callback, "cls", None) or getattr(callback, "view_class", None) or callback


def _routed_views():
    """{(file, view name)} for every routed view written at the top level of a file under apps/."""
    found = set()
    for view in _routed(get_resolver().url_patterns):
        view = inspect.unwrap(view)
        if not view.__module__.startswith("apps.") or "." in view.__qualname__:
            continue
        module = import_module(view.__module__)
        if getattr(module, view.__name__, None) is view:
            found.add((Path(module.__file__).resolve(), view.__name__))
    return found


def _module(path):
    return ".".join(["apps", *path.relative_to(APPS).with_suffix("").parts]).removesuffix(".__init__")


def test_the_source_gate_reads_every_routed_view_whatever_its_file_is_called(monkeypatch):
    """The guard walks the URL configuration, so a view written or built anywhere is read."""
    read = set()
    monkeypatch.setattr(source_gate_route_guards, "check_view",
                        lambda view, actions, error: read.add((view.__module__, view.__name__)))
    source_gate_route_guards.validate_routed_views(RuntimeError)
    routed = _routed_views()
    assert len(routed) > 500
    missed = {f"{path.name}::{name}" for path, name in routed if (_module(path), name) not in read}
    assert not missed, "routed views the source gate does not read:\n" + "\n".join(sorted(missed))
