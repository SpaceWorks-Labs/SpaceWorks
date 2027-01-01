"""Names that stay while files move must still lead to code, and the source gate must still read every view.

A periodic task keeps its Celery name, and several schedulers import the module from that name. The two
source gate guards choose files by their file name. Both break only at run time, or not at all, unless a
test asks. Needs no database.
"""
import inspect
import json
from importlib import import_module
from pathlib import Path, PurePosixPath
from unittest.mock import MagicMock

from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver

from apps.operations.cloud_jobs import work_adapters
from apps.operations.cloud_jobs.catalog import PeriodicTask, all_declarations, legacy_schedule
from apps.operations.cloud_jobs.work import WORK
from apps.operations.management.commands import run_scheduled_tasks
from apps.tenant_migration import source_gate_guards, source_gate_http_guards
from config import settings_beat

try:  # after the file layout move, a file is listed under the name it had before it
    from tests.layout_files import flat_path
except ImportError:
    flat_path = PurePosixPath

APPS = Path(settings.BASE_DIR).resolve() / "apps"
# Routed views a guard does not read today (their file name has no "views"), by guard. Neither list may grow.
UNREAD = json.loads((Path(__file__).with_name("source_gate_unread_views.json")).read_text(encoding="utf-8"))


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


def _label(path, name):
    return f"{flat_path(path.relative_to(APPS).as_posix()).as_posix()}::{name}"


def _module(path):
    return ".".join(["apps", *path.relative_to(APPS).with_suffix("").parts]).removesuffix(".__init__")


def missed_by_the_boundary_guard(monkeypatch):
    read = set()
    for check in ("_validate_view_class", "_validate_function_view"):
        monkeypatch.setattr(source_gate_http_guards, check, lambda node, module, error: read.add((module, node.name)))
    monkeypatch.setattr(source_gate_http_guards, "_uses_device_authenticator", lambda apps_dir: False)
    source_gate_http_guards.validate_authenticated_http_boundary(source_gate_guards.APPS_DIR, RuntimeError)
    routed = _routed_views()
    assert len(routed) > 500
    return {_label(path, name) for path, name in routed if (_module(path), name) not in read}


def missed_by_the_anonymous_guard(monkeypatch):
    read, trees = set(), source_gate_guards._trees

    def tagged(apps_dir):
        for path, module, tree in trees(apps_dir):
            for node in tree.body:
                node.source_file = Path(path).resolve()
            yield path, module, tree

    monkeypatch.setattr(source_gate_guards, "_trees", tagged)
    monkeypatch.setattr(source_gate_guards, "_class_allows_anonymous",
                        lambda klass: read.add((klass.source_file, klass.name)))
    source_gate_guards.discover_anonymous_http_mutations(source_gate_guards.APPS_DIR)
    return {_label(path, name) for path, name in _routed_views()
            if (path, name) not in read and inspect.isclass(getattr(import_module(_module(path)), name))}


def _newly_missed(found, guard):
    return "\n".join(sorted(found - {_flat(entry) for entry in UNREAD[guard]}))


def _flat(entry):
    path, _, name = entry.partition("::")
    return f"{flat_path(path).as_posix()}::{name}"


def test_the_authenticated_boundary_guard_reads_every_routed_view(monkeypatch):
    new = _newly_missed(missed_by_the_boundary_guard(monkeypatch), "boundary")
    assert not new, "routed views the authenticated boundary guard does not read:\n" + new


def test_the_anonymous_mutation_guard_reads_every_routed_view_class(monkeypatch):
    new = _newly_missed(missed_by_the_anonymous_guard(monkeypatch), "anonymous")
    assert not new, "routed view classes the anonymous mutation guard does not read:\n" + new
