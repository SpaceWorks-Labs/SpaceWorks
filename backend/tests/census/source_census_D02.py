"""Read-only AST index for D02; imports no product modules and executes no views.

Follow serializer inheritance/re-exports, schema helpers and view mixins. Response
schemas are deliberately excluded from request discovery. Unknown references are
reported, rather than treated as proof that a command is replay safe.
"""
import ast
import importlib.util
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
KEYS = {"operation_id", "idempotency_key", "client_command_id"}
PROMISE = re.compile(r"idempoten|replay.safe|duplicate success|same request twice|identify duplicate", re.I)
WRITES = {"post", "put", "patch", "delete", "create", "update", "partial_update", "destroy"}


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


def imports(tree, module, package=False):
    result = {}
    parent = module if package else module.rpartition(".")[0]
    pending = list(tree.body) if isinstance(tree, ast.Module) else list(ast.walk(tree))
    for node in pending:
        if isinstance(tree, ast.Module) and isinstance(node, (ast.If, ast.Try)):
            pending.extend(node.body)
            pending.extend(node.orelse)
            pending.extend(child for handler in getattr(node, "handlers", []) for child in handler.body)
        if isinstance(node, ast.ImportFrom):
            prefix = node.module or ""
            if node.level:
                prefix = importlib.util.resolve_name("." * node.level + prefix, parent)
            for alias in node.names:
                result[alias.asname or alias.name] = prefix + "." + alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                result[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
    return result


@dataclass(frozen=True)
class Operation:
    owner: str
    method: str
    path: str
    line: int
    signals: tuple

    @property
    def key(self):
        return self.owner + ":" + self.method.upper()


class Index:
    def __init__(self):
        self.trees, self.symbols, self.aliases, self.paths = {}, {}, {}, {}
        for root in (BACKEND / "apps", BACKEND / "config"):
            for path in sorted(root.rglob("*.py")):
                if {"migrations", "tests", "__pycache__"} & set(path.parts) or path.name.startswith("test_"):
                    continue
                parts = path.relative_to(BACKEND).with_suffix("").parts
                module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
                tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
                self.trees[module], self.paths[module] = tree, path.relative_to(BACKEND).as_posix()
                self.aliases[module] = imports(tree, module, parts[-1] == "__init__")
                for node in tree.body:
                    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.symbols[module + "." + node.name] = node
                    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                        for target in targets:
                            if isinstance(target, ast.Name):
                                self.symbols[module + "." + target.id] = node.value

    def resolve(self, module, name, local=None):
        aliases = {**self.aliases.get(module, {}), **(local or {})}
        first, _, rest = name.partition(".")
        target = aliases.get(first, module + "." + first) + ("." + rest if rest else "")
        seen = set()
        while target not in self.symbols and target not in seen:
            seen.add(target)
            prefix, _, leaf = target.rpartition(".")
            replacement = self.aliases.get(prefix, {}).get(leaf)
            if not replacement:
                break
            target = replacement
        return target

    @lru_cache(maxsize=None)
    def module_for(self, key):
        prefix = key
        while prefix not in self.trees:
            prefix = prefix.rpartition(".")[0]
            if not prefix:
                raise KeyError(key)
        return prefix

    def bases(self, key, seen=None):
        seen = set() if seen is None else seen
        if key in seen:
            return []
        seen.add(key)
        node = self.symbols.get(key)
        if not isinstance(node, ast.ClassDef):
            return []
        result = [key]
        for base in node.bases:
            result += self.bases(self.resolve(self.module_for(key), dotted(base)), seen)
        return result

    def handler(self, owner, method):
        for key in self.bases(owner):
            node = self.symbols[key]
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == method:
                    return self.module_for(key), child
        node = self.symbols.get(owner)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return self.module_for(owner), node
        return None, None

    def serializer(self, key):
        return any("Serializer" in dotted(base) for parent in self.bases(key)
                   for base in self.symbols[parent].bases)

    def request_signals(self, module, node, seen=None):
        """Inspect a request expression, including nested input serializers/schema dicts."""
        seen = set() if seen is None else seen
        result = set()
        if node is None:
            return result
        if isinstance(node, ast.ClassDef):
            # Input class inheritance matters; class methods are validation, not routes.
            children = [child for child in node.body if not isinstance(child, ast.ClassDef)]
            for base in node.bases:
                target = self.resolve(module, dotted(base))
                if target in self.symbols and target not in seen:
                    seen.add(target)
                    result |= self.request_signals(self.module_for(target), self.symbols[target], seen)
        else:
            children = [node]
        local = imports(node, module) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else None
        for child in children:
            for item in ast.walk(child):
                if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store) and item.id in KEYS:
                    result.add("input:" + item.id)
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    if item.value in KEYS:
                        result.add("input:" + item.value)
                    if PROMISE.search(item.value):
                        result.add("promise:" + item.value.replace("\n", " ")[:140])
                if not isinstance(item, (ast.Name, ast.Attribute)):
                    continue
                target = self.resolve(module, dotted(item), local)
                if target in seen or target not in self.symbols:
                    continue
                referenced = self.symbols[target]
                # Only follow serializers and schema values, never the entire service graph.
                if isinstance(referenced, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if isinstance(referenced, ast.ClassDef) and not self.serializer(target):
                    continue
                seen.add(target)
                result |= self.request_signals(self.module_for(target), referenced, seen)
        return result

    def signals(self, owner, method):
        module, handler = self.handler(owner, method)
        if handler is None and owner not in self.symbols:
            return set()
        # Do not traverse response=..., responses=... or OpenAPI operation_id=...
        signals = set()
        if handler is not None:
            copy = ast.parse(ast.unparse(handler)).body[0]
            for call in (item for item in ast.walk(copy) if isinstance(item, ast.Call)):
                call.keywords = [kw for kw in call.keywords if kw.arg not in {"responses", "response", "operation_id"}]
            signals = self.request_signals(module, copy)
        for key in self.bases(owner):
            cls = self.symbols[key]
            for item in cls.body:
                if isinstance(item, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "serializer_class" for t in item.targets):
                    signals |= self.request_signals(self.module_for(key), item.value)
        return signals

    def operations(self):
        found = {}
        for owner, node in self.symbols.items():
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {child.name for key in self.bases(owner) for child in self.symbols[key].body
                       if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name in WRITES}
            for method in methods:
                signals = self.signals(owner, method)
                if "webhook" in owner.lower():
                    signals.add("webhook-candidate")
                if signals:
                    module, handler = self.handler(owner, method)
                    row = Operation(owner, method, self.paths[module], handler.lineno, tuple(sorted(signals)))
                    found[row.key] = row
        return tuple(found[key] for key in sorted(found))


@lru_cache(maxsize=1)
def index():
    return Index()
