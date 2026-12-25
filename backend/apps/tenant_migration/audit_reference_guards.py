"""AST drift guard for id-bearing ``audit.record(..., meta=...)`` paths."""

import ast
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import apps
from apps.audit import constants as audit_constants
from apps.data_export.models import EXPORTED_MODELS

from .audit_reference_values import NOT_ROW_IDS, looks_like_audit_id, queried_id_columns
from .audit_reference_wrappers import wrapper_calls
from .audit_references import AUDIT_META_REFERENCES, AuditReferenceDisposition


APPS_DIR = Path(apps.__file__).resolve().parent
UNRESOLVED_ALLOWLIST = Path(__file__).with_name("audit_reference_unresolved.json")
# What the detector reports. An allow-list reason must say why the import is safe, never repeat these.
DETECTOR_CATEGORIES = frozenset({
    "dynamic action", "non-literal meta", "non-literal meta key", "dynamic context action",
})


@dataclass(frozen=True)
class UnresolvableAuditCall:
    path: str
    line: int
    reason: str
    fingerprint: str


@dataclass(frozen=True)
class AuditMetaDiscovery:
    actions: frozenset[str]
    meta_paths: frozenset[tuple[str, str]]
    id_paths: frozenset[tuple[str, str]]
    unresolvable: tuple[UnresolvableAuditCall, ...]


def audit_action_literals(tree):
    """Resolve only explicit action imports from the audit constants module."""
    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings[node.id] = bindings.get(node.id, 0) + 1
        elif isinstance(node, ast.arg):
            bindings[node.arg] = bindings.get(node.arg, 0) + 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler,
                               ast.MatchAs, ast.MatchStar)):
            bindings[node.name] = bindings.get(node.name, 0) + 1
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                bindings[name] = bindings.get(name, 0) + 1
    return {
        alias.asname or alias.name: value
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "apps.audit.constants"
        for alias in node.names
        if alias.name.endswith("_ACTION")
        and bindings[alias.asname or alias.name] == 1
        and isinstance(value := getattr(audit_constants, alias.name, None), str)
    }


def literal_audit_action(node, action_literals):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return action_literals.get(node.id)
    return None


def _wrapper_actions(node, literals):
    if isinstance(node, ast.IfExp):
        left, right = _wrapper_actions(node.body, literals), _wrapper_actions(node.orelse, literals)
        return left + right if left and right else ()
    action = literal_audit_action(node, literals)
    return (action,) if action is not None else ()


def _is_context_audit(node):
    return (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "audit"
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "ctx"
    )


def discover_audit_meta_references(apps_dir=APPS_DIR):
    actions, meta_paths, id_paths, unresolved, trees = set(), set(), set(), [], {}
    for path in sorted(Path(apps_dir).rglob("*.py")):
        if "migrations" in path.parts:
            continue
        trees[path] = tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        module_aliases, direct_names = _audit_record_imports(tree)
        action_literals = audit_action_literals(tree)
        for node in ast.walk(tree):
            if _is_context_audit(node):
                names = _wrapper_actions(_argument(node, 0, "action"), action_literals)
                if not names:
                    unresolved.append(_unresolved(path, node, "dynamic context action"))
                mapping = ast.Dict(
                    keys=[ast.Constant(item.arg) if item.arg is not None else None for item in node.keywords
                          if item.arg not in {"action", "row"}],
                    values=[item.value for item in node.keywords if item.arg not in {"action", "row"}],
                )
                for action in names:
                    actions.add(action)
                    _discover_dict(action, mapping, "", meta_paths, id_paths, unresolved, path, node)
                continue
            if not _is_record_call(node, module_aliases, direct_names):
                continue
            action_node = _argument(node, 1, "action")
            action = literal_audit_action(action_node, action_literals)
            meta = _argument(node, None, "meta")
            if action is None:
                unresolved.append(_unresolved(path, node, "dynamic action"))
            else:
                actions.add(action)
            if meta is None:
                continue
            if not isinstance(meta, ast.Dict):
                unresolved.append(_unresolved(path, node, "non-literal meta"))
                continue
            if action is not None:
                _discover_dict(action, meta, "", meta_paths, id_paths, unresolved, path, node)
    for path, node, names, meta in wrapper_calls(trees, apps_dir):
        if not isinstance(meta, ast.Dict):
            unresolved.append(_unresolved(path, node, "non-literal meta"))
            continue
        # `actions` stays the literal vocabulary; a wrapper's names are held by the presentation guard's prefixes.
        for action in names or {None}:  # an unread action matters only when the metadata names an id
            paths, ids = set(), set()
            _discover_dict(action, meta, "", paths, ids, unresolved, path, node)
            if action is not None:
                meta_paths |= paths
                id_paths |= ids
            elif ids:
                unresolved.append(_unresolved(path, node, "dynamic action"))
    return AuditMetaDiscovery(
        frozenset(actions), frozenset(meta_paths), frozenset(id_paths), tuple(unresolved)
    )


def validate_audit_meta_references(declarations=AUDIT_META_REFERENCES, *, discovery=None):
    from .reference_guards import ReferenceRegistryError

    discovery = discovery or discover_audit_meta_references()
    missing = discovery.id_paths - set(declarations) - NOT_ROW_IDS
    if missing:
        raise ReferenceRegistryError(
            f"audit meta ID paths drifted; missing={sorted(missing)}"
        )
    allowed = unresolved_allowlist()
    unexpected = []
    for item in discovery.unresolvable:
        key = (item.path, item.reason, item.fingerprint)
        if allowed[key] == 0:
            unexpected.append(f"{item.path}:{item.line} ({item.reason})")
        else:
            allowed[key] -= 1
    if unexpected:
        raise ReferenceRegistryError(f"Unresolved audit meta calls: {', '.join(unexpected)}")
    stale = sorted(f"{path} ({category})" for (path, category, _), left in allowed.items() if left)
    if stale:
        raise ReferenceRegistryError(f"Stale unresolved audit allow-list entries: {', '.join(stale)}")
    for edge, declaration in declarations.items():
        if declaration.disposition is AuditReferenceDisposition.REMAP:
            if declaration.target_model_label not in EXPORTED_MODELS:
                raise ReferenceRegistryError(
                    f"audit meta remap target is not exported: {edge} -> "
                    f"{declaration.target_model_label}"
                )
    return discovery


def unresolved_allowlist(path=UNRESOLVED_ALLOWLIST):
    """Allowed (path, category, fingerprint) counts; every entry carries a reviewed reason (decision 2074)."""
    from .reference_guards import ReferenceRegistryError

    allowed = Counter()
    for entry in json.loads(Path(path).read_text(encoding="utf-8")):
        reason = str(entry.get("reason") or "").strip()
        if entry.get("category") not in DETECTOR_CATEGORIES or not reason or reason in DETECTOR_CATEGORIES:
            raise ReferenceRegistryError(
                f"Unresolved audit allow-list entry needs a category and a reviewed reason: {entry.get('path')}"
            )
        allowed[(entry["path"], entry["category"], entry["fingerprint"])] += entry["count"]
    return allowed


def _discover_dict(action, mapping, prefix, meta_paths, id_paths, unresolved, path, call):
    for key_node, value in zip(mapping.keys, mapping.values):
        if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
            unresolved.append(_unresolved(path, call, "non-literal meta key"))
            continue
        key = key_node.value
        current = f"{prefix}.{key}" if prefix else key
        meta_paths.add((action, current))
        if looks_like_audit_id(key, value):
            id_paths.add((action, current))
        id_paths |= {(action, f"{current}[].{column}") for column in queried_id_columns(value)}
        if isinstance(value, ast.Dict):
            _discover_dict(action, value, current, meta_paths, id_paths, unresolved, path, call)
        elif isinstance(value, ast.DictComp) and _dict_key_looks_like_id(value.key):
            id_paths.add((action, f"{current}.<keys>"))
        elif isinstance(value, (ast.List, ast.Tuple, ast.ListComp, ast.GeneratorExp)):
            children = value.elts if isinstance(value, (ast.List, ast.Tuple)) else (value.elt,)
            for child in children:
                if isinstance(child, ast.Dict):
                    _discover_dict(action, child, f"{current}[]", meta_paths, id_paths, unresolved, path, call)


def _dict_key_looks_like_id(node):
    return (
        isinstance(node, ast.Attribute) and node.attr == "pk"
    ) or (
        isinstance(node, ast.Name)
        and (node.id == "id" or node.id.endswith(("_id", "_ids")))
    )


def _audit_record_imports(tree):
    module_aliases, direct_names = set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module == "apps.audit":
            module_aliases.update(
                item.asname or item.name
                for item in node.names
                if item.name == "services"
            )
        elif node.module in {
            "apps.audit.services",
            # Historical migration writer has the same action/meta positions and
            # must pass the same portable-reference and presentation drift checks.
            "apps.makerspaces.migration_support.fixed_roles_audit",
        }:
            direct_names.update(
                item.asname or item.name for item in node.names if item.name == "record"
            )
    return module_aliases, direct_names


def _is_record_call(node, module_aliases, direct_names):
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name):
        return node.func.id in direct_names
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "record"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in module_aliases
    )


def _argument(call, position, keyword):
    if position is not None and len(call.args) > position:
        return call.args[position]
    return next((item.value for item in call.keywords if item.arg == keyword), None)


def _unresolved(path, node, reason):
    try:
        relative = path.relative_to(APPS_DIR).as_posix()
    except ValueError:
        relative = str(path)
    fingerprint = hashlib.sha256(ast.dump(node).encode()).hexdigest()
    return UnresolvableAuditCall(relative, node.lineno, reason, fingerprint)
