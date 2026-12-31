"""Derive handler authority contracts from SOURCE (D07 round 5, stdlib AST only; never imports apps).

The role census needs, per (callback class, verb), the RBAC actions the handler REALLY enforces. R1-R3 wrote
those rows by hand for ~170 verbs. This module derives them mechanically, family by family, and the drift guard in
`test_role_contracts_derived_census_D07.py` re-derives them and compares with the committed JSON, so a handler
that gains, loses or changes an authority call turns the guard red instead of silently changing its contract.

A verb gets a contract only when its authority is a constant action reached UNCONDITIONALLY:
* `require_action(user, Action.X, space)` or `if not rbac.can(user, Action.X, space): raise PermissionDenied`
  (or a 403 response) before any write, directly, in an `if`-free `with` body, in a same-module/same-class helper
  (one or two calls deep, action bound to a constant argument) or in the DRF hook the generic view runs
  (get_queryset/get_object/perform_*), or in a permission class's has_permission -> clause ("all", (X,));
* `rbac.scope_by_action(user, Action.X, qs)` / `makerspaces_for_action(user, Action.X)` with no gate -> ("filter", (X,)).
Anything else (event permissions, identity, ANY/OR gates, variable actions, unresolved custom authority calls,
unresolved custom permission classes) is a NAMED GAP carrying the fact that stopped it. Nothing is inferred from a path.
"""
import ast
from functools import lru_cache
from pathlib import Path
from tests.census.adapters.d07_derive_source import (  # noqa: E402
    APPS, GENERIC, NEUTRAL_PERMISSIONS, VERBS, _name, source)
from tests.census.adapters.d07_derive_scan import MAX_DEPTH, SOFT_DEPTH, Scan, _calls, _simple  # noqa: E402,F401


def _permission_names(src, mro):
    for mod, name in mro:
        for node in src.classes[(mod, name)].body:
            if isinstance(node, ast.Assign) and any(_name(t) == "permission_classes" for t in node.targets):
                value = node.value
                return mod, [_name(e) for e in getattr(value, "elts", [])]
    return None, None


ENTRY = {"get": "retrieve", "post": "create", "put": "update", "patch": "partial_update", "delete": "destroy"}


def _implicit_chain(verb, generics, methods):
    """The overridden DRF hooks a generic view runs for `verb` (framework defaults carry no authority)."""
    listing = bool({"ListAPIView", "ListCreateAPIView"} & set(generics))
    entry = "list" if verb == "get" and listing else ENTRY[verb]
    if entry in methods:
        return [entry]
    fetch = "get_object" if "get_object" in methods else "get_queryset"
    chain = {"get": ["get_queryset"] if listing else [fetch], "post": ["perform_create"],
             "put": [fetch, "perform_update"], "patch": [fetch, "perform_update"],
             "delete": [fetch, "perform_destroy"]}[verb]
    return [name for name in chain if name in methods]


def _derive_class(src, key):
    mro, generics = src.mro(key)
    methods, ladders = {}, {}
    for k in reversed(mro):
        for node in src.classes[k].body:
            if isinstance(node, ast.FunctionDef):
                methods[node.name] = (k[0], node)
                ladders.setdefault(node.name, []).insert(0, (k[0], node))  # most derived first

    def super_next(name, func):
        rungs = ladders.get(name, [])
        for index, (_mod, node) in enumerate(rungs):
            if node is func and index + 1 < len(rungs):
                return rungs[index + 1]
        return None
    consts = {}
    for k in reversed(mro):  # class-level constants, most derived last so it wins
        for node in src.classes[k].body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                consts[node.targets[0].id] = (k[0], node.value)
    verbs = {v for v in VERBS if v in methods}
    for name in generics:
        verbs.update(GENERIC.get(name, ()))
    rows, gaps = {}, {}
    pmod, perms = _permission_names(src, mro)
    for verb in sorted(verbs):
        scan = Scan(src)
        scan.current_method = lambda n: methods.get(n)
        scan.class_consts = consts
        scan.super_next = super_next
        clauses = set()
        if perms is None:
            scan.gaps.append("no permission_classes found")
        for perm in perms or ():
            if perm in NEUTRAL_PERMISSIONS or perm in {"IsActiveSuperAdmin"}:
                continue
            found = src.resolve_class(pmod, perm)
            hp = None
            if found:
                for node in src.classes[found].body:
                    if isinstance(node, ast.FunctionDef) and node.name == "has_permission":
                        hp = node
            if hp is None:
                scan.gaps.append(f"unresolved permission class {perm}")
                continue
            pscan = Scan(src)
            pscan.current_method = lambda n: None
            sub, _ = pscan.gates(found[0], hp, {}, 1, False)
            # A has_permission that only asks "does this actor hold the action anywhere" is a pre-gate, not a
            # per-space contract; the handler's own gate is the contract. Only its ALL clauses and unresolved
            # authority facts carry over.
            clauses |= {c for c in sub if c[0] == "all"}
            scan.gaps += [g for g in pscan.gaps if g.startswith("unresolved authority") or g.startswith("conditional")]
        handler = methods.get(verb)
        if handler is not None:
            sub, _ = scan.gates(handler[0], handler[1], {}, 0, True)
            clauses |= sub
            delegates = any(isinstance(c.func, ast.Attribute) and c.func.attr in (verb, ENTRY[verb])
                            and isinstance(c.func.value, ast.Call) and _name(c.func.value.func) == "super"
                            for c in _calls(handler[1]))
            chain = _implicit_chain(verb, generics, methods) if delegates else []
        else:
            chain = _implicit_chain(verb, generics, methods)
        for hook in chain:
            sub, _ = scan.gates(methods[hook][0], methods[hook][1], {}, 1, False)
            clauses |= sub
        label = f"{key[0]}.{key[1]}"
        if scan.gaps:
            gaps[(label, verb.upper())] = sorted(set(scan.gaps))
        elif clauses:
            rows[(label, verb.upper())] = sorted(clauses)
        else:
            gaps[(label, verb.upper())] = sorted(set(scan.deep)) or ["no constant action authority call reached"]
    return rows, gaps


@lru_cache(maxsize=1)
def derive():
    """({(class path, VERB): [(kind, (actions...))]}, {(class path, VERB): [fact...]}) over every view class."""
    src = source()
    rows, gaps = {}, {}
    for key in sorted(src.classes):
        if not (key[0].split(".")[-1].startswith("views") or "views" in key[0] or key[0].endswith("_views")
                or "closed_notice" in key[0]):
            continue
        src.trim()  # memory cap (686): drop resident ASTs between classes, never within one derivation
        r, g = _derive_class(src, key)
        rows.update(r)
        gaps.update(g)
    return rows, gaps


DATA = Path(__file__).resolve().parents[1] / "derived_role_contracts_census_D07.json"


def hand_reviewed():
    """Keys the earlier rounds reviewed by hand; those rows stay authoritative and are never re-derived."""
    import sys
    sys.path.insert(0, str(APPS.parent))
    from tests.census.role_contracts_census_D07 import ADDITIONAL_POLICY
    return set(ADDITIONAL_POLICY) | {("apps.admin_api.views_inventory_products.InventoryListCreateView", "GET"),
        ("apps.admin_api.views_inventory_products.InventoryListCreateView", "POST"),
        ("apps.admin_api.views_inventory_products.InventoryDetailView", "GET"),
        ("apps.admin_api.views_inventory_products.InventoryDetailView", "PATCH"),
        ("apps.admin_api.views_assets.InventoryAssetDetailView", "PATCH")}


def rows_to_json(rows, skip):
    out = {}
    for (cls, verb), clauses in sorted(rows.items()):
        if (cls, verb) not in skip:
            out.setdefault(cls, {})[verb] = [[kind, list(actions)] for kind, actions in clauses]
    return out


REMOVE_LIVE = "--remove-live-rows"


def live_routes():
    """{(class path, VERB)} of every mounted view: a row for one of these still has a route to guard."""
    from tests.census.inventory_census_D07 import operations
    return {(f"{op.cls.__module__}.{op.cls.__qualname__}", op.method) for op in operations() if op.cls}


def main(argv):
    """`--write` regenerates the table. It names every row it would remove, and writes nothing when one of them is a
    mounted route (unless REMOVE_LIVE): that is how 34 contracts were once lost. A new hand row is not a removal."""
    import json
    derived, gaps = derive()
    skip = hand_reviewed()
    fresh = rows_to_json(derived, skip)
    if "--write" in argv:
        committed = json.loads(DATA.read_text(encoding="utf-8"))
        removed = sorted((cls, verb) for cls, verbs in committed.items() for verb in verbs
                         if verb not in fresh.get(cls, {}) and (cls, verb) not in skip)
        live = live_routes() if removed else set()
        for cls, verb in removed:
            why = "; ".join(gaps.get((cls, verb), ["no longer derived"]))
            print("remove", verb, cls, "(route exists)" if (cls, verb) in live else "(no route)", why)
        if live.intersection(removed) and REMOVE_LIVE not in argv:
            print(f"Nothing written: add a hand row for each existing route, or repeat with {REMOVE_LIVE}.")
            return 1
        DATA.write_text(json.dumps(fresh, indent=1, sort_keys=True) + chr(10), encoding="utf-8", newline=chr(10))
    print(len(derived), "derived verbs;", len(gaps), "named gaps")
    return 0


if __name__ == "__main__":  # cd backend && python -m tests.census.adapters.d07_derive --write
    import os
    import sys

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()
    sys.exit(main(sys.argv))
