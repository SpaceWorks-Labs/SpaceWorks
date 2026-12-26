"""Query-free events entry registration for HTTP/native, commands and workers.

URL modules and Celery's registry are discovered, rather than a second route
allowlist. Command names come from the existing capability registry. This layer
only establishes strict scope; it never supplies admission or authority.
"""
from importlib import import_module
from inspect import isclass, isfunction
from pathlib import Path
from contextvars import ContextVar
import sys

from celery import current_app
from celery.signals import task_postrun, task_prerun
from django.core.signals import request_started
from django.dispatch import receiver
from django.urls import URLPattern, URLResolver

from apps.encryption.events_admission import is_strict_entry, strict_entry, strict_scope

ENTRIES = {}
#: Publish into their CALLER's admission (scope or request holder); a fresh
#: wrapper around them would discard what they publish. Registered, never rebound.
#: `organizer_notice` only guards the send around it: as an entry it would start a scope without an admission.
PUBLISHERS = frozenset({"services_capabilities.admit_capabilities", "services_capabilities.authority_read",
                        "notice_admission.organizer_notice"})
_ROOT = Path(__file__).parent
_task_scopes = ContextVar("events_worker_strict_scopes", default=())


def _modules(pattern):
    for path in sorted(_ROOT.rglob(pattern)):
        if "migrations" not in path.parts:
            yield import_module("apps.events." + ".".join(path.relative_to(_ROOT).with_suffix("").parts))


def _register(key, owner, name, *, fresh=True):
    callback = getattr(owner, name)
    wrapped = strict_entry(callback, fresh=fresh)
    setattr(owner, name, wrapped)
    ENTRIES[key] = wrapped
    return callback, wrapped


def _commands():
    from .services_capabilities import COMMAND_CAPABILITIES
    replacements = {}
    for command in COMMAND_CAPABILITIES:
        if command == "direct":
            from .services_write_boundary import write_boundary
            ENTRIES[command] = strict_entry(write_boundary)
            continue
        module_name, name = command.rsplit(".", 1)
        if command in PUBLISHERS:
            ENTRIES[command] = strict_entry(getattr(import_module("apps.events." + module_name), name))
            continue
        parts = module_name.split(".")
        owners_path = []
        while not _ROOT.joinpath(*parts).with_suffix(".py").exists():
            owners_path.insert(0, parts.pop())
        module = import_module("apps.events." + ".".join(parts))
        if owners_path:
            owner = module
            for part in owners_path:
                owner = getattr(owner, part)
            old, new = _register(command, owner, name)
            replacements[old] = new
            continue
        if isfunction(getattr(module, name, None)):
            old, new = _register(command, module, name)
            replacements[old] = new
        else:
            # Class handlers and provider methods have short names in the table.
            owners = [value for value in vars(module).values() if isclass(value)
                      and value.__module__ == module.__name__ and isfunction(vars(value).get(name))]
            for owner in owners:
                old, new = _register(command + ":" + owner.__name__, owner, name)
                replacements[old] = new
            if not owners:
                factories = {"services_registration_preparation": "ordinary_form",
                             "website_preparation": "prepared_page_write"}
                factory = factories.get(module_name) if name == "wrapped" else _nested_owner(module, name)
                if factory is None:
                    raise RuntimeError("Unresolvable events admission command: " + command)
                # Generated callbacks are scoped by their factory at definition time.
                ENTRIES[command] = strict_entry(getattr(module, factory))
    return replacements


def _nested_owner(module, name):
    """A nested @event_write callback is strict at definition: event_write returns strict_entry.

    Only that decorator qualifies; any other unresolvable command still fails startup.
    """
    import ast
    from inspect import getsource
    for outer in ast.parse(getsource(module)).body:
        if not isinstance(outer, ast.FunctionDef):
            continue
        for inner in ast.walk(outer):
            if inner is not outer and isinstance(inner, ast.FunctionDef) and inner.name == name and any(
                    getattr(getattr(item, "func", item), "id", None) == "event_write"
                    for item in inner.decorator_list):
                return outer.name
    return None


def _task_modules():
    """Every events module declaring a Celery task, not only tasks*.py (R26 finding 1)."""
    for path in sorted(_ROOT.rglob("*.py")):
        if "migrations" in path.parts or path.name == "runtime_registry.py":
            continue
        text = path.read_text(encoding="utf-8-sig")
        if "shared_task" in text or ".task(" in text:
            import_module("apps.events." + ".".join(path.relative_to(_ROOT).with_suffix("").parts))


def _workers(replacements):
    _task_modules()
    for module in _modules("tasks*.py"):
        for name, value in tuple(vars(module).items()):
            if isfunction(value) and value.__module__ == module.__name__:
                old, new = _register(module.__name__ + "." + name, module, name, fresh=False)
                replacements[old] = new
    # Finalizes lazy @shared_task proxies, including tasks outside tasks*.py.
    for name, task in current_app.tasks.items():
        if task.run.__module__.startswith("apps.events."):
            _register("task:" + name, task, "run")


#: Service/workflow modules plus the events-owned private engine families (R26 finding 1):
#: preparation entries, the credential engine and the print/roster/badge projections.
SERVICE_PATTERNS = ("services*.py", "*workflow*.py", "*preparation*.py", "*print_boundary*.py",
                    "credentials/*.py", "checkin_roster*.py", "badge_desk*.py", "badge_credentials*.py")


def _providers(replacements):
    """Exported provider entries (the install manifest) are strict entries themselves."""
    from .certificates.install_manifest import PROVIDERS
    for dotted in PROVIDERS.values():
        module_name, name = dotted.rsplit(".", 1)
        if not module_name.startswith("apps.events."):
            continue  # Another app's provider keeps that app's own admission.
        module = import_module(module_name)
        target = getattr(module, name)
        if not isfunction(target) and callable(getattr(target, "run", None)):
            if "task:" + target.name not in ENTRIES:  # A Celery task provider: its run is the entry.
                _register("task:" + target.name, target, "run")
        elif not is_strict_entry(target):
            old, new = _register(dotted, module, name, fresh=False)
            replacements[old] = new
        else:
            ENTRIES[dotted] = target


def _services(replacements):
    """Undeclared helpers in service/workflow modules cannot bypass the fence."""
    from .services_capabilities import COMMAND_CAPABILITIES
    names = {command.rsplit(".", 1)[0] for command in COMMAND_CAPABILITIES if command != "direct"}
    modules = {module.__name__: module for pattern in SERVICE_PATTERNS for module in _modules(pattern)}
    for name in names:
        parts = name.split(".")
        while not _ROOT.joinpath(*parts).with_suffix(".py").exists():
            parts.pop()
        module = import_module("apps.events." + ".".join(parts))
        modules[module.__name__] = module
    for module in modules.values():
        for name, value in tuple(vars(module).items()):
            if not isfunction(value) or value.__module__ != module.__name__:
                continue
            if module.__name__.removeprefix("apps.events.") + "." + name in PUBLISHERS:
                continue  # Publishes into the caller's scope; it is not an entry.
            old, new = _register(module.__name__ + "." + name, module, name, fresh=False)
            replacements[old] = new


def _routes(patterns):
    from .runtime_responses import http_dispatch, http_entry
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            _routes(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            callback = pattern.callback
            if callback.__module__.startswith("apps.events."):
                view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
                if isclass(view):
                    # Keep DRF's URL callback inspectable by the claim-route guard.
                    # Dispatch still encloses authentication, admission and rendering.
                    view.dispatch = http_dispatch(view.dispatch)
                else:
                    pattern.callback = http_entry(callback)


def install():
    replacements = _commands()
    _workers(replacements)
    _services(replacements)
    _providers(replacements)
    # Imported aliases must refer to the registered entry too, in EVERY loaded
    # module: another app holding `from apps.events... import f` must not keep
    # the unscoped function (R26 finding 1). Later imports read the module
    # attribute, which is already the entry. All callbacks retain __wrapped__,
    # signatures and source names for policy checks.
    for module in tuple(sys.modules.values()):
        try:
            namespace = module.__dict__
        except Exception:  # lazy third-party module proxies
            continue
        if not isinstance(namespace, dict):
            continue
        for name, value in tuple(namespace.items()):
            if isfunction(value) and value in replacements and replacements[value] is not value:
                setattr(module, name, replacements[value])
    for module in (*_modules("urls*.py"), *_foreign_url_modules()):
        for name, value in tuple(vars(module).items()):
            if isinstance(value, (tuple, list)) and value and all(
                    isinstance(item, (URLPattern, URLResolver)) for item in value):
                _routes(value)


def _foreign_url_modules():
    """Another app's urlconf that mounts an events view (e.g. the public share routes)."""
    apps_root = _ROOT.parent
    for path in sorted(apps_root.rglob("*urls*.py")):
        if _ROOT in path.parents or "migrations" in path.parts:
            continue
        if "apps.events" in path.read_text(encoding="utf-8-sig"):
            yield import_module("apps." + ".".join(path.relative_to(apps_root).with_suffix("").parts))


@receiver(request_started, weak=False, dispatch_uid="events_runtime_root_routes")
def wrap_root_routes(sender=None, **kwargs):
    """Backstop once every app is ready: no resolved events route stays unscoped."""
    request_started.disconnect(dispatch_uid="events_runtime_root_routes")
    from django.urls import get_resolver
    _routes(get_resolver().url_patterns)


@task_prerun.connect(weak=False)
def register_late_worker(sender=None, **kwargs):
    """Scope even a Celery tracer that cached run before late registration."""
    if sender is not None and sender.run.__module__.startswith("apps.events."):
        _register("task:" + sender.name, sender, "run")
        scope = strict_scope(fresh=True)
        scope.__enter__()
        _task_scopes.set((*_task_scopes.get(), scope))


@task_postrun.connect(weak=False)
def leave_worker_scope(sender=None, **kwargs):
    scopes = _task_scopes.get()
    if scopes and sender is not None and sender.run.__module__.startswith("apps.events."):
        _task_scopes.set(scopes[:-1])
        scopes[-1].__exit__(None, None, None)
