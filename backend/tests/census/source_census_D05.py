"""Read-only AST inventory for D05; no Django initialization or database access."""
import ast
import os
import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "apps"
IGNORED = {"migrations", "tests", "__pycache__"}
WRITES = {"create", "get_or_create", "update_or_create", "bulk_create"}


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    if isinstance(node, ast.Call):
        return dotted(node.func)
    return ""


@dataclass(frozen=True)
class Function:
    path: str
    name: str
    node: ast.AST
    aliases: dict

    @property
    def key(self):
        return self.path + ":" + self.name

    @cached_property
    def calls(self):
        return tuple(n for n in ast.walk(self.node) if isinstance(n, ast.Call))

    @cached_property
    def bindings(self):
        aliases = dict(self.aliases)
        for node in ast.walk(self.node):
            if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Name):
                continue
            target = dotted(node.value)
            if isinstance(node.value, ast.Call) and target.endswith("get_model"):
                args = node.value.args
                if all(isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in args):
                    label = ".".join(arg.value for arg in args)
                    if label.lower() == "payments.payment":
                        target = "apps.payments.models.Payment"
            parts = target.split(".")
            expanded = ".".join([aliases.get(parts[0], parts[0]), *parts[1:]])
            if ".Payment" in expanded or expanded.endswith((".create_payment", ".raise_priced")):
                aliases[node.targets[0].id] = expanded
        return aliases

    def resolve(self, node):
        parts = dotted(node).split(".")
        return ".".join([self.bindings.get(parts[0], parts[0]), *parts[1:]])


@lru_cache(maxsize=1)
def sources():
    result = {}
    for folder, directories, files in os.walk(ROOT):
        directories[:] = sorted(set(directories) - IGNORED)
        for name in sorted(files):
            if name.endswith(".py"):
                path = Path(folder) / name
                result[path.relative_to(ROOT).as_posix()] = ast.parse(path.read_text(encoding="utf-8-sig"))
    return result


@lru_cache(maxsize=1)
def functions():
    result = {}
    for path, tree in sources().items():
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    aliases[alias.asname or alias.name] = (node.module or "") + "." + alias.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    aliases[alias.asname or alias.name.split(".")[0]] = (
                        alias.name if alias.asname else alias.name.split(".")[0])

        def visit(parent, prefix=""):
            for node in ast.iter_child_nodes(parent):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = prefix + node.name
                    if not isinstance(node, ast.ClassDef):
                        fn = Function(path, name, node, aliases)
                        result[fn.key] = fn
                    visit(node, name + ".")
                else:
                    visit(node, prefix)
        visit(tree)
    return result


@lru_cache(maxsize=1)
def quantizers():
    return {key: fn for key, fn in functions().items() if any(
        isinstance(c.func, ast.Attribute) and c.func.attr == "quantize" for c in fn.calls)}


@lru_cache(maxsize=1)
def ledger_creators():
    """Include aliases, chained QuerySets, constructors and bulk/upsert paths."""
    result = {}
    for key, fn in functions().items():
        for call in fn.calls:
            resolved = fn.resolve(call.func)
            if (resolved.endswith(".Payment") or
                    (".Payment." in resolved and resolved.rsplit(".", 1)[-1] in WRITES)):
                result[key] = fn
    return result


@lru_cache(maxsize=1)
def charge_seams():
    return {key: fn for key, fn in functions().items() if any(
        fn.resolve(call.func).split(".")[-1] in {"create_payment", "raise_priced"} for call in fn.calls)
        and not key.endswith(":create_payment")}


def decimal_declarations():
    result = {}
    for path, tree in sources().items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for assign in node.body:
                if not isinstance(assign, (ast.Assign, ast.AnnAssign)) or not isinstance(assign.value, ast.Call):
                    continue
                call = assign.value
                if dotted(call.func).split(".")[-1] not in {"DecimalField", "MoneyDecimalField"}:
                    continue
                # Serializer precision is a separate boundary; enumerate model declarations only.
                if "serializers" in dotted(call.func) or "model" not in Path(path).stem:
                    continue
                target = assign.targets[0] if isinstance(assign, ast.Assign) else assign.target
                key = f"{path}:{node.name}.{dotted(target)}"
                result[key] = (call, assign.lineno)
    return result


@lru_cache(maxsize=1)
def calculators():
    """Arithmetic entry points calling the shared money/quote builders, across all apps."""
    helpers = {"q", "quantize_money", "money", "line", "round_down", "to_minor_units",
               "to_provider_minor_units", "tax_on", "largest_remainder"}
    result = {}
    for key, fn in functions().items():
        for call in fn.calls:
            target = fn.resolve(call.func)
            if target.startswith("apps.payments.") and target.rsplit(".", 1)[-1] in helpers:
                result[key] = fn
    return result


@lru_cache(maxsize=1)
def money_arithmetic():
    """Independent sweep catches money arithmetic that never calls a shared helper."""
    roots = ("payments/", "shop/", "events/orders", "events/service_payments", "events/programme_charges",
             "bookings/service_payments", "makerspaces/membership", "makerspaces/volunteer",
             "hardware_requests/loan_charges", "machines/sessions_billing", "machines/job_charges",
             "machines/service_payments")
    token = re.compile("amount|price|cost|fee|tax|discount|total|balance|gross|net|dues|refund|saving|share|worth|owed|mrr|arpu|paid")
    return {key: fn for key, fn in functions().items() if fn.path.startswith(roots) and any(
        isinstance(node, (ast.BinOp, ast.AugAssign)) and any(
            isinstance(value, (ast.Name, ast.Attribute)) and token.search(dotted(value))
            for value in ast.walk(node)) for node in ast.walk(fn.node))}
