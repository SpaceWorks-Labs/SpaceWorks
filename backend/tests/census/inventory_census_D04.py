"""D04 source inventory. Importing this module never imports product code.

Function identities use lexical owners, not line numbers. Fingerprints exclude
locations, so unrelated line insertions do not silently bless changed time logic.
The intentionally broad candidate set includes false positives for human review.
"""
import ast
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

BACKEND = Path(__file__).resolve().parents[2]
SOURCE_EXCLUSIONS = {
    "migrations": "Historical schema/data programs are not live product scheduling operations.",
    "tests": "Test clocks and fixtures are outside the product-code policy.",
    "__pycache__": "Interpreter bytecode caches are not Python source operations.",
    "test_*.py": "Application-local test modules are fixtures, not live product operations.",
}
TIME_NAME = re.compile(
    r"schedul|deadline|renew|expir|reminder|month|quota|term_end|cadence|retention|recurr|opening|closing|period|grace|due|interval|reset_at")
TIME_CALLS = frozenset({
    "now", "today", "utcnow", "localdate", "localtime", "to_local", "local_now",
    "local_day_bounds", "timedelta", "relativedelta", "month_start", "_month_start",
    "is_open", "next_open_interval", "fy_bounds", "fy_end_at", "fy_start_at",
    "bounded_not_after", "term_end", "effective_due", "effective_pickup_deadline",
    "ZoneInfo", "date", "next_opening", "live_claim", "require_live",
})
# Report builders with no clock call of their own: the caller's ``date_range`` is applied to a stored instant through
# ``reports_common.apply_range`` (a half-open window on a tenant-local day span). Listed explicitly, one reviewed
# entry per builder, because the helper is shared by dozens of functions that have no time contract of their own.
REPORT_WINDOW_OPERATIONS = frozenset({
    "apps/operations/reports_completeness_ops.py::build_incidents_register",
    "apps/operations/reports_completeness_ops.py::build_machine_jobs",
    "apps/operations/reports_completeness_people.py::build_guest_passes_export",
})
# Keep reviewed entry points whose time checks live in helpers. A caller stays
# discoverable only while it still makes the delegation its proof exercises.
TIME_DELEGATES = {
    "apps/apiclients/person_auth.py::_throttle": "_budget_key",
    "apps/apiclients/person_auth.py::PersonalAccessTokenAuthentication.authenticate": "self._record_activity",
    "apps/backup/object_restore_cleanup.py::_clean": "_clean_row",
    "apps/backup/services_access.py::consume_download_token": "_claim_download",
    "apps/data_export/services.py::consume_download_token": "_claim_download",
    "apps/events/transfers.py::send_offer": "clock_text",
    "apps/payments/account_change_mail.py::_text": "clock_text",
    "apps/payments/pay_links.py::_send": "clock_text",
    "apps/shop/tasks.py::sweep_shop_task": "sweep_sale_costs",
}
TIME_FIELD = re.compile(r"(?:due|expir|deadline|scheduled|starts_at|ends_at|not_after|next_run|\bnow\b|\btoday\b)")


@dataclass(frozen=True)
class Operation:
    key: str
    path: str
    line: int
    fingerprint: str
    signals: tuple[str, ...]


@dataclass(frozen=True)
class Site:
    key: str
    operation: str
    path: str
    line: int
    expression: str
    fingerprint: str
    kind: str


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


def against_clock(value):
    """``now`` or ``today``, or a span added to or taken from one (``now - LEASE``): a limit against the clock."""
    sides = ((value,) if not isinstance(value, ast.BinOp) or not isinstance(value.op, (ast.Add, ast.Sub))
             else (value.left, value.right))
    return any(dotted(side).split(".")[-1] in {"now", "today"} for side in sides)


def fingerprint(node):
    # ast.dump omits optional empty fields on 3.14 but includes them on CI's
    # 3.12. Normalize those defaults ourselves, without location attributes.
    def normalized(value):
        if isinstance(value, ast.AST):
            fields = {name: normalized(item) for name, item in ast.iter_fields(value)
                      if item is not None and item != []}
            return {"_type": type(value).__name__, **fields}
        if isinstance(value, list):
            return [normalized(item) for item in value]
        if isinstance(value, bytes):
            return {"_bytes": value.hex()}
        if isinstance(value, complex):
            return {"_complex": [value.real, value.imag]}
        if value is Ellipsis:
            return {"_ellipsis": True}
        return value
    payload = json.dumps(normalized(node), sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


class Inventory(ast.NodeVisitor):
    def __init__(self, path, tree):
        self.path, self.tree = path, tree
        self.owners, self.operations, self.sites = [], [], []
        self.aliases = {}
        self.import_fingerprints = []
        self.seen = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.import_fingerprints.append(fingerprint(node))
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.aliases[alias.asname or alias.name] = alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    self.aliases[alias.asname or alias.name] = node.module + "." + alias.name

    def resolved(self, node):
        name = dotted(node)
        head, _, tail = name.partition(".")
        return self.aliases.get(head, head) + ("." + tail if tail else "")

    def bound_fingerprint(self, node):
        # A same-spelled to_local imported from a different module must not
        # inherit an exemption just because the function body is unchanged.
        imports = json.dumps((self.aliases, self.import_fingerprints), sort_keys=True, separators=(",", ":"))
        return sha256((fingerprint(node) + "\0" + imports).encode()).hexdigest()

    def visit_ClassDef(self, node):
        self.owners.append(node.name)
        self.generic_visit(node)
        self.owners.pop()

    def visit_FunctionDef(self, node):
        self.owners.append(node.name)
        operation_key = self.path + "::" + ".".join(self.owners)
        delegated = TIME_DELEGATES.get(operation_key)
        signals = set()
        # Do not attribute a nested function's clock to its enclosing function.
        pending = list(node.body) + list(node.decorator_list)
        while pending:
            child = pending.pop()
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(child, ast.Call):
                callee = dotted(child.func)
                if callee == delegated:
                    signals.add("delegation:" + callee)
                name = callee.split(".")[-1]
                if name in TIME_CALLS or name in {"shared_task", "task"}:
                    signals.add("call:" + name)
                for kw in child.keywords:
                    if kw.arg and kw.arg.endswith(("__lt", "__lte", "__gt", "__gte")) and (
                            TIME_FIELD.search(kw.arg) or against_clock(kw.value)):
                        signals.add("query:" + kw.arg)  # a limit against the clock, whatever the column is called
            if isinstance(child, ast.Compare) and any(
                isinstance(item, (ast.Name, ast.Attribute)) and TIME_FIELD.search(dotted(item))
                for item in ast.walk(child)
            ):
                signals.add("temporal-comparison")
            pending.extend(ast.iter_child_nodes(child))
        if TIME_NAME.search(node.name) or node.name in {"live_claim", "require_live"}:
            signals.add("name")
        if operation_key in REPORT_WINDOW_OPERATIONS:
            signals.add("report-window")
        if signals:
            self.operations.append(Operation(
                operation_key, self.path, node.lineno, self.bound_fingerprint(node), tuple(sorted(signals))))
        self.generic_visit(node)
        self.owners.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        name = self.resolved(node.func)
        kind = None
        if name in {"datetime.datetime.now", "datetime.datetime.utcnow", "datetime.date.today"}:
            # Explicit offsets, including positional tz arguments, are aware clocks.
            aware = bool(node.args and not (isinstance(node.args[0], ast.Constant) and node.args[0].value is None))
            aware |= any(k.arg == "tz" and not (isinstance(k.value, ast.Constant) and k.value.value is None)
                         for k in node.keywords)
            kind = "aware-clock" if name.endswith(".now") and aware else "naive-clock"
        elif name in {"django.utils.timezone.localdate", "django.utils.timezone.localtime"}:
            kind = "calendar-bypass"
        elif name == "zoneinfo.ZoneInfo":
            kind = "zone-construction"
        elif isinstance(node.func, ast.Attribute) and node.func.attr == "date":
            # Instant -> day conversions must be reviewed even through an alias.
            kind = "date-extraction"
        if kind:
            operation = self.path + "::" + (".".join(self.owners) or "<module>")
            token = (operation, kind)
            self.seen[token] = self.seen.get(token, 0) + 1
            self.sites.append(Site(
                f"{operation}#{kind}:{self.seen[token]}", operation, self.path, node.lineno,
                ast.unparse(node), fingerprint(node), kind))
        self.generic_visit(node)

@lru_cache(maxsize=1)
def census():
    operations, sites, beat, files = [], [], {}, []
    for root in (BACKEND / "apps", BACKEND / "config"):
        for path in sorted(root.rglob("*.py")):
            if any(part in SOURCE_EXCLUSIONS for part in path.parts):
                continue
            if path.name.startswith("test_"):
                continue
            relative = path.relative_to(BACKEND).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=relative)
            files.append(relative)
            visitor = Inventory(relative, tree)
            visitor.visit(tree)
            operations.extend(visitor.operations)
            sites.extend(visitor.sites)
            # Include dormant/tombstoned schedules, not just this deployment's settings.
            for node in ast.walk(tree):
                if isinstance(node, ast.Dict):
                    for key, value in zip(node.keys, node.values):
                        if (isinstance(key, ast.Constant) and key.value == "task"
                                and isinstance(value, ast.Constant) and isinstance(value.value, str)
                                and value.value.startswith("apps.")):
                            beat.setdefault(value.value, []).append((relative, value.lineno))
                if (relative == "apps/operations/cloud_jobs/catalog.py"
                        and isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and node.value.startswith("apps.") and node.value.count(".") >= 3):
                    # This registry stores task paths in tuples, then creates
                    # Beat entries dynamically from PeriodicTask.path.
                    beat.setdefault(node.value, []).append((relative, node.lineno))
    for task, locations in sorted(beat.items()):
        path, line = locations[0]
        operations.append(Operation("beat::" + task, path, line,
                                    sha256(task.encode()).hexdigest(), ("beat",)))
    return tuple(operations), tuple(sites), beat, tuple(files)


if __name__ == "__main__":
    from collections import Counter
    operations, sites, beat, files = census()
    print({"files": len(files), "operations": len(operations), "beat": len(beat),
           "sites": dict(Counter(site.kind for site in sites))})
