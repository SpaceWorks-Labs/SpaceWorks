"""Staff handlers that return money, personal details or a stored file, and the checks each one reaches.

Built on `member_scope_walk` (static, no database). Both halves are read from what the handler references, so
they over-report rather than miss: a listed handler may only mention a word, and a reached check may guard
one branch only. The decision table records the reached checks, so a removed check or a new handler fails.
"""
import ast
import importlib
import re
from functools import lru_cache

from django.urls import get_resolver

from tests.admin_api import member_scope_walk as walk

KINDS = {
    "money": re.compile(r"amount|balance|payment|refund|payout|revenue|outstanding|price|_fee\b|budget|invoice|"
                        r"receipt|settlement|ledger|\bcharge", re.IGNORECASE),
    "person": re.compile(r"email|phone|requester|member_name|display_name|username|holder|borrower|answers|"
                         r"date_of_birth|full_name"),
    "file": re.compile(r"download|presign|object_key|artifact|csv_response|xlsx|export_response|"
                       r"StreamingHttpResponse|FileResponse|signed_url"),
}
# A check is "reached" when the walk arrives in one of these modules.
CHECKS = {
    "unit": walk.SCOPE_MODULES | {
        "apps.events.unit_scope", "apps.events.hackathons.application_scope",
        "apps.payments.event_payouts.unit_scope", "apps.operations.report_unit_scope",
        "apps.operations.report_member_scope", "apps.operations.report_schedule_reach",
        "apps.operations.ledger_visibility"},
    "window": {"apps.accounts.pii_presentation", "apps.hardware_requests.display"},
}


def _defs(module):
    try:
        return walk._module(module)[0]
    except TypeError:  # a namespace package has no file of its own
        return {}


@lru_cache(maxsize=None)
def _imports(name):
    """name -> (module, original) for one module. Relative imports count: the barrels here use them."""
    try:
        module = importlib.import_module(name)
        with open(module.__file__, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (ImportError, AttributeError, OSError, TypeError):
        return {}
    package = module.__spec__.parent.split(".")
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        base = package[:len(package) - node.level + 1] if node.level else []
        source = ".".join([*base, *([node.module] if node.module else [])])
        if source.startswith("apps"):
            for alias in node.names:
                found[alias.asname or alias.name] = (source, alias.name)
    return found


def _resolve(module, name, depth=0):
    if name in _defs(module):
        return module, name
    if name in _imports(module) and depth < 6:
        return _resolve(*_imports(module)[name], depth + 1)
    return None


def _targets(module, node):
    imports = _imports(module)
    for child in ast.walk(node):
        target = None
        if isinstance(child, ast.Name):
            target = _resolve(module, child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id in imports:
            source, original = imports[child.value.id]
            target = _resolve(f"{source}.{original}", child.attr) or _resolve(source, child.attr)
        if target:
            yield target


def _source(module, name):
    return ast.unparse(_defs(module)[name])


def _nearby(parts):
    """The handler's own source and what it references directly (its serializers and services)."""
    words = [ast.unparse(node) for _, node in parts]
    for module, name in {target for module, node in parts for target in _targets(module, node)}:
        if not walk._SKIP.search(module):
            words.append(_source(module, name))
    return "\n".join(words)


def _reached(parts):
    """Every module the whole walk from this handler arrives in."""
    queue = [target for module, node in parts for target in _targets(module, node)]
    seen, modules = set(), {module for module, _ in parts}
    while queue:
        module, name = item = queue.pop()
        if item in seen:
            continue
        seen.add(item)
        modules.add(module)
        if not walk._SKIP.search(module):
            queue.extend(_targets(module, _defs(module)[name]))
    return modules


def decision_of(parts):
    """"money,person | unit,window" for a sensitive handler, "permission" standing for neither; else None."""
    words = _nearby(parts)
    kinds = [kind for kind, pattern in KINDS.items() if pattern.search(words)]
    if not kinds:
        return None
    modules = _reached(parts)
    checks = [check for check, homes in CHECKS.items() if modules & homes]
    return f"{','.join(kinds)} | {','.join(checks) or 'permission'}"


@lru_cache(maxsize=1)
def sensitive_handlers():
    """{handler key: decision string} over every staff handler a unit-limited or unwindowed person can call."""
    found = {}
    for view in set(walk._views(get_resolver())):
        if walk._superadmin_only(view):
            continue
        for key, parts, *hooks in walk._handlers(view):
            decision = decision_of([*parts, *(part for group in hooks for part in group)])
            if decision:
                found[key] = decision
    return found
