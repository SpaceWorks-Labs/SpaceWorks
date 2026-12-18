"""Source enumeration for the D01 creator-join census (CX9 C4, decision 587).

Pure ``ast`` + stdlib so it runs without Django. Two populations:

* **admission sites**: every function under ``backend/apps`` that calls a quota admission
  helper (``HELPERS``), keyed ``"<path>::<qualname>"`` with the static limit keys it names.
  Calls inside the shared quota modules (``WRAPPER_FILES``) are plumbing, not sites; a
  function decorated with ``reserved_presign`` is the site of its own presign admission.
* **creator roots**: for each site, the outermost functions that reach it through a
  name-resolved reverse call graph (view methods, admin actions, tasks, commands). A root's
  transport class comes from where it lives (``transport_of``).

The call graph is a static approximation (no dynamic dispatch), pinned by the drift guard so a
new caller or a vanished one fails the census until it is reviewed.
"""
import ast
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
HELPER_MODULES = frozenset({
    "apps.makerspaces.limits", "apps.makerspaces.limits_check", "apps.makerspaces.limits_usage",
    "apps.makerspaces.limits_reservations", "apps.makerspaces.limits_uploads",
    "apps.makerspaces.storage_reservations", "apps.managed_hosting.extra_quotas",
    "apps.managed_hosting.space_quotas", "apps.managed_hosting.platform_limits",
})
WRAPPER_FILES = frozenset("makerspaces/" + n for n in (
    "limits.py", "limits_check.py", "limits_usage.py", "limits_reservations.py", "limits_uploads.py",
    "storage_reservations.py")) | frozenset("managed_hosting/" + n for n in (
    "extra_quotas.py", "space_quotas.py", "platform_limits.py"))
HELPERS = frozenset({
    "check_quota", "check_extra_quota", "check_extra_quota_locked", "check_scoped_quota",
    "extra_quota_allows", "check_storage_class", "check_space_quota", "require_payment_capacity",
    "platform_refusal", "channel_refusal", "rail_refusal", "reserve_notification_quota",
    "check_upload_headroom", "check_upload_size", "charge_upload", "presign_reservation", "reserved_presign",
})
# Helpers whose key is implied by the helper itself rather than passed as an argument.
IMPLIED_KEYS = {
    "require_payment_capacity": ("payments_monthly_count", "payments_monthly_amount"),
    "rail_refusal": ("platform_payments_monthly_count", "platform_payments_monthly_amount"),
    "check_upload_headroom": ("storage",), "check_upload_size": ("upload_bytes",),
    "presign_reservation": ("storage",), "reserved_presign": ("storage",),
}
STORAGE_KEYS = frozenset({"storage", "upload_bytes", "storage_evidence_bytes", "storage_public_images_bytes"})
BADGE_PRINT_SITE = "events/badge_prints.py::check_print_start"
CARD_JOB_ENQUEUE = ("apps.card_designs.jobs", "enqueue")


def _module(path):
    parts = path.relative_to(APPS).with_suffix("").parts
    name = "apps." + ".".join(parts)
    return name[: -len(".__init__")] if name.endswith(".__init__") else name


def _rel(path):
    return path.relative_to(APPS).as_posix()


def _imports(tree, module, is_package):
    package = module if is_package else module.rsplit(".", 1)[0]
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            source = node.module or ""
            if node.level:
                base = package.split(".")
                base = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                source = ".".join(base + ([node.module] if node.module else []))
            for alias in node.names:
                names[alias.asname or alias.name] = (source, alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names[alias.asname or alias.name.split(".")[0]] = (alias.name, None)
    return names


def _target(func, names, module, stack):
    """Resolve a call to ``(module, name)`` or None."""
    if isinstance(func, ast.Name):
        if func.id in names:
            source, attr = names[func.id]
            return (source, attr) if attr else None
        return (module, func.id)
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        owner = func.value.id
        if owner in names:
            source, attr = names[owner]
            return (f"{source}.{attr}" if attr else source, func.attr)
        if owner in ("self", "cls") and len(stack) >= 2:
            return (module, stack[-2] + "." + func.attr)
    return None


def _literal_strings(tree):
    return {target.id: node.value.value for node in tree.body if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
            for target in node.targets if isinstance(target, ast.Name)}


@lru_cache(maxsize=None)
def _imported_string(module, name):
    if not module.startswith("apps.") or not name or not name.isupper():
        return None
    path = APPS.joinpath(*module.split(".")[1:])
    path = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
    if not path.is_file():
        return None
    return _literal_strings(ast.parse(path.read_text(encoding="utf-8"))).get(name)


def _key_of(call, helper, constants, imports):
    if helper in IMPLIED_KEYS:
        return IMPLIED_KEYS[helper]
    if helper == "charge_upload":
        kind = next((k.value for k in call.keywords if k.arg == "kind"), None)
        value = kind.value if isinstance(kind, ast.Constant) else "public_image"
        return ("storage_evidence_bytes" if value == "evidence" else "storage_public_images_bytes",)
    argument = call.args[1] if len(call.args) > 1 else next(
        (k.value for k in call.keywords if k.arg in ("key", "channel")), None)
    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
        return (argument.value,)
    if isinstance(argument, ast.Name):
        if argument.id in constants:
            return (constants[argument.id],)
        if argument.id in imports:
            value = _imported_string(*imports[argument.id])
            if value is not None:
                return (value,)
    return ("<dynamic>",)


def _assigned(node, name):
    for statement in node.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in statement.targets
        ):
            return statement.value
    return None


@lru_cache(maxsize=1)
def _card_job_kinds():
    model = ast.parse((APPS / "card_designs/models_jobs.py").read_text(encoding="utf-8"))
    card_job = next(node for node in model.body if isinstance(node, ast.ClassDef) and node.name == "CardJob")
    kind = next(node for node in card_job.body if isinstance(node, ast.ClassDef) and node.name == "Kind")
    choices = {item.targets[0].id: item.value.elts[0].value for item in kind.body
               if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name)
               and isinstance(item.value, ast.Tuple) and isinstance(item.value.elts[0], ast.Constant)}
    return set(ast.literal_eval(_assigned(model, "BULK_KINDS"))), choices


def _may_print_event_badges(call):
    """Card jobs reach the admission only for a bulk kind with scope='event'."""
    keywords = {keyword.arg: keyword.value for keyword in call.keywords}
    scope = keywords.get("scope")
    if isinstance(scope, ast.Constant) and scope.value != "event":
        return False
    kind = call.args[2] if len(call.args) > 2 else keywords.get("kind")
    bulk, choices = _card_job_kinds()
    if isinstance(kind, ast.Constant):
        return kind.value in bulk
    if isinstance(kind, ast.Attribute) and ast.unparse(kind.value) == "CardJob.Kind" and kind.attr in choices:
        return choices[kind.attr] in bulk
    return True  # A variable subject or kind remains a proof obligation.


def _serializer_hook(call, stack, serializers):
    if len(stack) != 2 or stack[0] not in serializers:
        return None
    action = {"perform_create": "create", "perform_update": "update"}.get(stack[1])
    function = call.func
    if action and isinstance(function, ast.Attribute) and function.attr == "save" and isinstance(
        function.value, ast.Name
    ) and function.value.id == "serializer":
        module, serializer_class = serializers[stack[0]]
        return module, f"{serializer_class}.{action}"
    return None


@lru_cache(maxsize=1)
def scan():
    """Collect site keys, reverse caller edges and possible callers of the event print branch."""
    sites, calls = defaultdict(set), defaultdict(set)
    event_print_callers = set()
    for path in sorted(APPS.rglob("*.py")):
        rel = _rel(path)
        if "/migrations/" in rel or "/tests/" in rel:
            continue
        module = _module(path)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = _imports(tree, module, path.name == "__init__.py")
        constants = _literal_strings(tree)
        serializers = {}
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                value = _assigned(node, "serializer_class")
                target = _target(value, names, module, [])
                if target is not None:
                    serializers[node.name] = target

        def visit(node, stack):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    inner = stack + [child.name]
                    for decorator in getattr(child, "decorator_list", ()):
                        if isinstance(decorator, ast.Call):
                            target = _target(decorator.func, names, module, inner)
                            if target and target[1] == "reserved_presign" and target[0] in HELPER_MODULES:
                                sites[f"{rel}::{'.'.join(inner)}"].update(IMPLIED_KEYS["reserved_presign"])
                    visit(child, inner)
                    continue
                if isinstance(child, ast.Call):
                    caller = (module, ".".join(stack) or "<module>")
                    target = _target(child.func, names, module, stack) or _serializer_hook(child, stack, serializers)
                    if target:
                        calls[target].add(caller)
                        if target == CARD_JOB_ENQUEUE and _may_print_event_badges(child):
                            event_print_callers.add(caller)
                        if target[1] in HELPERS and target[0] in HELPER_MODULES and rel not in WRAPPER_FILES:
                            sites[f"{rel}::{caller[1]}"].update(_key_of(child, target[1], constants, names))
                visit(child, stack)
        visit(tree, [])
    return {site: tuple(sorted(keys)) for site, keys in sites.items()}, calls, event_print_callers


def sites():
    return scan()[0]


def roots(site, depth=8):
    """Outermost callers reaching ``site`` (itself when nothing calls it)."""
    _, calls, event_print_callers = scan()
    rel, qual = site.split("::")
    start = ("apps." + rel[:-3].replace("/", ".").removesuffix(".__init__"), qual)
    seen, frontier, found = set(), [start], set()
    for _ in range(depth):
        following = []
        for node in frontier:
            if node in seen:
                continue
            seen.add(node)
            callers = set(calls.get(node, ()))
            if site == BADGE_PRINT_SITE and node == CARD_JOB_ENQUEUE:
                callers.intersection_update(event_print_callers)
            callers.discard(node)
            if not callers:
                found.add(node)
            following.extend(callers)
        frontier = following
    found.update(n for n in frontier if n not in seen)
    return tuple(sorted(f"{m.removeprefix('apps.')}::{q}" for m, q in found))


def transport_of(root):
    """Coarse transport class of a creator root, from its location only."""
    module, qual = root.split("::")
    leaf = module.rsplit(".", 1)[-1]
    if ".management.commands." in module:
        return "command"
    if leaf.startswith("tasks") or leaf.endswith("_tasks") or ".tasks" in module:
        return "worker"
    if "admin" in leaf and "Admin" in qual.split(".")[0] and not qual.split(".")[0].endswith("View"):
        return "control"
    if qual.split(".")[0].endswith(("View", "ViewSet", "Mixin", "Base")):
        return "http"
    if "tenant_migration" in module or "backup" in module or "restore" in leaf or "import" in leaf:
        return "import_restore"
    return "internal"
