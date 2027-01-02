"""D10 inventory. Discovery never imports a test or executes application commands."""
import ast
import inspect
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ROOT / "apps"
STATE_NAMES = frozenset({"status", "state"})


@lru_cache(maxsize=1)
def source_trees():
    # Management commands are included: they can mutate the same state machines.
    paths = []
    for directory, folders, files in os.walk(APPS):
        folders[:] = sorted(set(folders) - {"migrations", "tests", "__pycache__"})
        paths.extend(Path(directory) / name for name in files if name.endswith(".py"))
    return tuple((path, ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path)))
                 for path in sorted(paths))


def module_name(path):
    return ".".join(path.relative_to(ROOT).with_suffix("").parts)


@dataclass(frozen=True)
class Field:
    key: str
    path: str
    line: int
    choices: str


@lru_cache(maxsize=1)
def declared_state_fields():
    """All models.*Field declarations named status/state with choices, including uninstalled apps."""
    fields = []
    for path, tree in source_trees():
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            for node in cls.body:
                if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = {n.id for n in targets if isinstance(n, ast.Name)} & STATE_NAMES
                call = node.value
                if not names or not isinstance(call, ast.Call):
                    continue
                function = call.func
                if not (isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name)
                        and function.value.id == "models" and function.attr.endswith("Field")):
                    continue
                choices = next((kw.value for kw in call.keywords if kw.arg == "choices"), None)
                if choices is not None:
                    for name in names:
                        fields.append(Field(f"{module_name(path)}.{cls.name}.{name}",
                                            path.relative_to(ROOT).as_posix(), node.lineno,
                                            ast.unparse(choices)))
    return tuple(sorted(fields, key=lambda field: field.key))


def live_state_fields():
    """Django's registry supplements AST discovery (inherited fields, imported field classes)."""
    from django.apps import apps

    return {f"{model.__module__}.{model.__name__}.{field.name}": (model, field)
            for model in apps.get_models() if model.__module__.startswith("apps.")
            for field in model._meta.fields if field.name in STATE_NAMES and field.choices}


@dataclass(frozen=True)
class Writer:
    key: str
    path: str
    line: int
    fields: tuple


class _Writers(ast.NodeVisitor):
    def __init__(self, path, models=None):
        self.path, self.scope, self.found = path, [], {}
        self.models = models or {}

    def visit_ClassDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node):
        self.scope.append(node.name)
        # 1290 sweep: discover the finish writer through its local update mapping; backend/apps/card_designs/job_runner.py:51
        if self.scope == ["_finish"] and self.path == APPS / "card_designs/job_runner.py":
            assignments = {target.id: statement.value for statement in node.body
                           if isinstance(statement, ast.Assign) for target in statement.targets
                           if isinstance(target, ast.Name)}
            values = assignments.get("values")
            update = assignments.get("updated")
            if (isinstance(values, ast.Dict) and isinstance(update, ast.Call)
                    and ast.unparse(update) == "CardJob.objects.filter(pk=job.pk, state=CardJob.State.RUNNING, "
                    "lease_until=job.lease_until).update(**values)"):
                self.record(update, {key.value for key in values.keys if isinstance(key, ast.Constant)} & STATE_NAMES)
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def record(self, node, names):
        if not self.scope or not names:
            return
        key = f"{module_name(self.path)}.{'.'.join(self.scope)}"
        line, found = self.found.setdefault(key, (node.lineno, set()))
        found.update(names)

    def visit_Attribute(self, node):
        if isinstance(node.ctx, ast.Store) and node.attr in STATE_NAMES:
            self.record(node, {node.attr})
        self.generic_visit(node)

    def visit_Call(self, node):
        function = node.func
        constructor = function.id if isinstance(function, ast.Name) else getattr(function, "attr", "")
        if constructor in self.models:
            self.record(node, set(self.models[constructor]))
        if isinstance(function, ast.Attribute) and function.attr in {
                "create", "acreate", "bulk_create", "abulk_create", "get_or_create", "aget_or_create",
                "update_or_create", "aupdate_or_create"}:
            receiver = function.value
            if isinstance(receiver, ast.Attribute):
                model = ast.unparse(receiver.value).split(".")[-1]
                self.record(node, set(self.models.get(model, ())))
        if isinstance(function, ast.Attribute) and function.attr in {
                "update", "aupdate", "create", "acreate", "get_or_create", "update_or_create",
                "aget_or_create", "aupdate_or_create", "bulk_update", "abulk_update", "save", "asave"}:
            names = {kw.arg for kw in node.keywords} & STATE_NAMES
            for arg in [*node.args, *(kw.value for kw in node.keywords)]:
                if isinstance(arg, (ast.List, ast.Tuple)):
                    names |= {value.value for value in arg.elts if isinstance(value, ast.Constant)
                              and value.value in STATE_NAMES}
                if isinstance(arg, ast.Dict):
                    names |= {value.value for value in arg.keys if isinstance(value, ast.Constant)
                              and value.value in STATE_NAMES}
            self.record(node, names)
        if isinstance(function, ast.Name) and function.id == "setattr" and len(node.args) > 1:
            name = node.args[1]
            if isinstance(name, ast.Constant) and name.value in STATE_NAMES:
                self.record(node, {name.value})
        self.generic_visit(node)


@lru_cache(maxsize=1)
def state_writers():
    """Conservative writer candidates, including nested functions and QuerySet bulk updates.

    Ambiguous receivers stay in the inventory. They require a reviewed classification;
    discovery must not decide that an unknown writer is harmless.
    """
    result = []
    models = {}
    for field in declared_state_fields():
        models.setdefault(field.key.split(".")[-2], set()).add(field.key.split(".")[-1])
    for path, tree in source_trees():
        aliases = dict(models)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                aliases.update({name.asname: models[name.name] for name in node.names
                                if name.asname and name.name in models})
        visitor = _Writers(path, aliases)
        visitor.visit(tree)
        result.extend(Writer(key, path.relative_to(ROOT).as_posix(), line, tuple(sorted(names)))
                      for key, (line, names) in visitor.found.items())
    return tuple(sorted(result, key=lambda writer: writer.key))


@dataclass(frozen=True)
class ReadRoute:
    key: str
    name: str
    template: str
    handler: object
    list_hint: bool
    method: str
    view_cls: object = None


@lru_cache(maxsize=1)
def http_routes():
    """Every mounted DRF read/write; ambiguous/scalar GETs remain obligations.

    Keep regex routes and unnamed routes, aliases and router actions. No path/name
    heuristic is allowed to silently exclude an unpaginated list APIView.
    """
    from django.urls import URLPattern, URLResolver, get_resolver
    from rest_framework.mixins import ListModelMixin
    from rest_framework.views import APIView

    def walk(patterns, prefix="", namespace=""):
        for entry in patterns:
            template = prefix + str(entry.pattern)
            if isinstance(entry, URLResolver):
                child = namespace + (entry.namespace + ":" if entry.namespace else "")
                yield from walk(entry.url_patterns, template, child)
                continue
            if not isinstance(entry, URLPattern):
                continue
            callback = entry.callback
            cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            # Django RedirectView also has http_method_names, including write
            # aliases. It is not a DRF API operation (nor a stateful command).
            if cls is None or not issubclass(cls, APIView):
                continue
            actions = getattr(callback, "actions", {})
            name = namespace + entry.name if entry.name else ""
            for verb in ("get", "post", "put", "patch", "delete"):
                method = actions.get(verb, verb)
                handler = getattr(cls, method, None)
                if handler is None or verb not in cls.http_method_names:
                    continue
                try:
                    source = inspect.getsource(handler)
                except (OSError, TypeError):
                    source = ""
                hint = verb == "get" and (issubclass(cls, ListModelMixin) or method == "list" or any(
                    token in source for token in ("many=True", "paginate_queryset", "get_paginated_response")))
                key = f"{verb.upper()} /{template} [{cls.__module__}.{cls.__name__}.{method}]"
                yield ReadRoute(key, name, "/" + template, handler, hint, verb.upper(), cls)

    return tuple(sorted(walk(get_resolver().url_patterns), key=lambda route: route.key))


@lru_cache(maxsize=1)
def read_routes():
    return tuple(route for route in http_routes() if route.method == "GET")


def declared_read_candidates():
    """Source-only GET/list candidates for an inventory when Django is unavailable.

    This is deliberately NOT a substitute for the mounted resolver inventory.
    Inheritance, URL inclusion and deployment settings are resolved by http_routes.
    """
    found = []
    for path, tree in source_trees():
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {child.name for child in node.body if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))}
            bases = {ast.unparse(base).split(".")[-1] for base in node.bases}
            if methods & {"get", "list"} or bases & {"ListAPIView", "ListCreateAPIView", "ModelViewSet", "ReadOnlyModelViewSet"}:
                found.append(Writer(f"{module_name(path)}.{node.name}", path.relative_to(ROOT).as_posix(),
                                    node.lineno, tuple(sorted(methods & {"get", "list"}))))
    return tuple(sorted(found, key=lambda row: row.key))


def choices(model, field="status"):
    return tuple(value for value, _label in model._meta.get_field(field).flatchoices)


def assert_classified(actual, cases, exemptions):
    """Missing cases, expired exemptions and contradictory classifications all fail."""
    actual, cases = set(actual), set(cases)
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
               for reason in exemptions.values()), "Every exemption needs a one-line reviewable reason"
    assert cases.isdisjoint(exemptions), "An operation cannot be both proven and exempt"
    assert actual == cases | set(exemptions), {
        "missing_cases": sorted(actual - cases - set(exemptions)),
        "stale_cases": sorted((cases | set(exemptions)) - actual),
    }
