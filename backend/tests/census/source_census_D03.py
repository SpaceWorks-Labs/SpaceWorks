"""Source-only write census. Never imports application modules or starts Django.

Include all save/bulk/raw writes, plus updates naming a model number/state field.
Unknown/dynamic fields remain candidates; the proof pass must refuse uncertainty.
Site identities use function-relative ordinals, so unrelated line shifts are harmless.
"""
import ast
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tests.census.fingerprint_census_D03 import fingerprint

BACKEND = Path(__file__).resolve().parents[2]
WRITE_METHODS = {"save", "save_base", "bulk_update", "_update", "update_or_create"}
INSERT_METHODS = {"create", "acreate", "bulk_create", "abulk_create", "get_or_create", "aget_or_create"}
OTHER_METHODS = {"update", "aupdate", "asave", "save_stock_change", "execute", "executemany",
                 "abulk_update", "aupdate_or_create"}
NUMBER_TYPES = {"IntegerField", "BigIntegerField", "SmallIntegerField", "PositiveIntegerField",
                "PositiveSmallIntegerField", "PositiveBigIntegerField", "DecimalField", "FloatField",
                "MoneyDecimalField", "DurationField"}


def dotted(node):
    return ast.unparse(node) if node is not None else ""


def calls(node):
    return [n for n in ast.walk(node) if isinstance(n, ast.Call)]


def literal_strings(node):
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        if all(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in node.elts):
            return tuple(n.value for n in node.elts)
    return None


@dataclass
class Site:
    key: str
    path: str
    function: str
    line: int
    kind: str
    receiver: str
    fields: tuple
    node: ast.Call
    owner: ast.AST
    parents: dict

    @property
    def fingerprint(self):
        # A code change needs review even when its ordinal/key remains the same.
        return fingerprint(self.owner)


class Writes(ast.NodeVisitor):
    def __init__(self, path, tree, fields):
        self.path, self.tree, self.fields = path, tree, fields
        self.parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        self.stack, self.owners, self.sites, self.ordinals = [], [], [], Counter()

    def visit_ClassDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.owners.append(node)
        self.generic_visit(node)
        self.owners.pop()
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        method = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if method not in WRITE_METHODS | INSERT_METHODS | OTHER_METHODS:
            self.generic_visit(node)
            return
        receiver = dotted(node.func.value) if isinstance(node.func, ast.Attribute) else ""
        if method == "save_stock_change" and node.args:
            receiver = dotted(node.args[0])
        keywords = {k.arg: k.value for k in node.keywords}
        names = None
        if method in INSERT_METHODS:
            # Admission can change an aggregate without updating a parent column
            # (seats, booking overlaps, quota receipts). Never omit insert seams.
            names = ("<insert/admission>",)
        elif method in {"update", "aupdate", "update_or_create", "aupdate_or_create"}:
            names = tuple(k for k in keywords if k in self.fields)
            if None in keywords or method.endswith("update_or_create"):
                names = ("<dynamic>",)
        elif method in {"bulk_update", "abulk_update"}:
            names = literal_strings(keywords.get("fields") or (node.args[1] if len(node.args) > 1 else None))
        elif method in {"save", "save_base", "asave", "save_stock_change"}:
            names = literal_strings(keywords.get("update_fields"))
        elif method == "_update":
            names = ("<dynamic>",)
        elif method in {"execute", "executemany"}:
            # Include dynamic SQL: it cannot be silently certified as a read.
            sql = node.args[0] if node.args else None
            if not isinstance(sql, ast.Constant) or not isinstance(sql.value, str):
                names = ("<dynamic-sql>",)
            # Catalog DDL and TRUNCATE are persisted mutations too (decision 805); session-only SET/RESET are not.
            elif re.search(r"\b(UPDATE|INSERT|DELETE|MERGE|CALL|COPY|TRUNCATE|GRANT|REVOKE|ALTER|CREATE|DROP)\b",
                           re.sub(r"\bFOR\s+(?:NO\s+KEY\s+)?UPDATE\b", "", sql.value, flags=re.I), re.I):
                names = ("<sql>",)
            else:
                self.generic_visit(node)
                return
        else:
            self.generic_visit(node)
            return
        if names is None:
            names = ("<dynamic>",)
        elif method not in INSERT_METHODS and not any(name.startswith("<") for name in names):
            names = tuple(name for name in names if name in self.fields)
        if names:
            function = ".".join(self.stack) or "<module>"
            signature = f"{self.path}::{function}::{method}"
            self.ordinals[signature] += 1
            key = f"{signature}#{self.ordinals[signature]}"
            self.sites.append(Site(key, self.path, function, node.lineno, method,
                                   receiver, names, node, self.owners[-1] if self.owners else self.tree,
                                   self.parents))
        self.generic_visit(node)


@lru_cache(maxsize=1)
def census():
    # These non-numeric fields control active QR holds and single-admission replay.
    fields = {"status", "state", "qr_ids", "submission_key_fingerprint", "submission_payload_fingerprint"}
    trees, declarations = {}, []
    paths = sorted(p for root in ("apps", "config") for p in (BACKEND / root).rglob("*.py"))
    for path in paths:
        if {"migrations", "__pycache__", "tests"} & set(path.parts) or path.name.startswith("test_"):
            continue
        relative = path.relative_to(BACKEND).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=relative)
        trees[relative] = tree
    classes = [(path, node) for path, tree in trees.items() for node in ast.walk(tree)
               if isinstance(node, ast.ClassDef)]
    model_names = {"Model", "AbstractUser", "AbstractBaseUser"}
    while True:
        derived = {node.name for _, node in classes
                   if any(dotted(base).rsplit(".", 1)[-1] in model_names for base in node.bases)}
        if derived <= model_names:
            break
        model_names |= derived
    for relative, cls in classes:
        if cls.name not in model_names:
            continue
        for node in cls.body:
            value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
            if not isinstance(value, ast.Call):
                continue
            kind = dotted(value.func).rsplit(".", 1)[-1]
            if kind in NUMBER_TYPES or kind == "BooleanField" or any(k.arg == "choices" for k in value.keywords):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        fields.add(target.id)
                        declarations.append((relative, node.lineno, target.id, kind))
    sites = []
    for path, tree in trees.items():
        visitor = Writes(path, tree, fields)
        visitor.visit(tree)
        sites.extend(visitor.sites)
    return trees, tuple(declarations), tuple(sites)
