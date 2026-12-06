"""Does a cited test reference the route it is cited for? (decision 1195, CITE-AUDIT). Pure logic over ``Fact``/``Scan``.

A citation is relevant when the test (see ``cite_scan``) names the route by URL name, by path, by view class or
backing service function, by command name (commands/admin actions), or when a JSON pins file the test reads lists the
route name (a sweep). ``ubiquitous`` removes service names used by many views (audit.record, can, ...), which would
make every test look relevant.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from .cite_scan import PLACEHOLDER, scan
from .matrix_kit import UNCOVERED

HERE = Path(__file__).parent
UBIQUITOUS_AT = 6  # an ident bound by more views than this identifies none of them
_SWEEP_IDENTS = {"http_routes", "get_resolver", "url_patterns", "route_enum", "control_actions"}


def citations(registry):
    """Yield (key, cell, node_id) for every cited node of every cell (``seen`` is route-level evidence, not a cell)."""
    for key, e in registry.items():
        for state, nodes in e["states"].items():
            if nodes != UNCOVERED:
                for n in nodes:
                    yield key, f"states:{state}", n
        for cell in ("roles", "tenancy"):
            if e[cell] != UNCOVERED:
                for n in e[cell]:
                    yield key, cell, n


def ubiquitous(facts) -> set:
    """Names bound by more than UBIQUITOUS_AT distinct routes (counted per route name, not per method)."""
    users: dict = {}
    for key, fact in facts.items():
        for ident in fact.idents | fact.views:
            users.setdefault(ident, set()).add(key[1] if fact.kind != "http" else key[0])
    return {i for i, routes in users.items() if len(routes) > UBIQUITOUS_AT}


def _path_regex(route: str) -> re.Pattern:
    body = re.sub(r"<\w+>", PLACEHOLDER, route)
    return re.compile("".join("[^/]+" if p == PLACEHOLDER else re.escape(p) for p in re.split(f"({PLACEHOLDER})", body))
                      + r"/?(?:\?.*)?$")


def _path_hit(route: str, consts) -> bool:
    if not route or len(route.strip("/")) < 3:
        return False
    rx = _path_regex(route)
    plain = re.sub(r"<\w+>", "x", route)
    for text in consts:
        if "/" not in text:
            continue
        flat = text.replace(PLACEHOLDER, "x")
        if rx.search(flat):
            return True
        if text.startswith(PLACEHOLDER):  # f"{BASE}/clients/{id}/": the base is a prefix the test built elsewhere
            tail = flat[1:].split("?", 1)[0].rstrip("/")
            literal = [seg for seg in tail.split("/") if seg and seg != "x"]
            if (len(literal) >= 2 or any(len(seg) >= 12 for seg in literal)) and plain.rstrip("/").endswith(tail):
                return True
    return False


def _cover_hit(route: str, consts) -> bool:
    """A helper joins the path from pieces (``admin(space, "/{pk}/claim/confirm")`` over ``".../donations"``).
    Hit when one reachable constant is a literal PREFIX of the route, another a literal SUFFIX, and together they cover it."""
    plain = re.sub(r"<\w+>", "x", route).rstrip("/")
    heads, tails = [], []
    for text in consts:
        head = text.rstrip(PLACEHOLDER).replace(PLACEHOLDER, "x").split("?", 1)[0]
        tail = text.replace(PLACEHOLDER, "x").split("?", 1)[0].rstrip("/")
        if len(head.strip("/").split("/")) >= 3 and plain.startswith(head.rstrip("/")) and len(head) >= 8:
            heads.append(head.rstrip("/"))
        if len(tail.replace("x", "").strip("/")) >= 5 and plain.endswith(tail) and "/" in plain:
            tails.append(tail)
    return any(len(h) + len(t) >= len(plain) - 1 for h in heads for t in tails)  # -1: the joining slash


def _name_hit(fact, consts) -> bool:
    names = {n for n in (fact.name, fact.full_name) if n}
    if not names:
        return False
    for text in consts:
        if text in names:
            return True
        if PLACEHOLDER in text and "/" not in text and len(text.replace(PLACEHOLDER, "")) >= 8:
            rx = re.compile("".join(".+" if p == PLACEHOLDER else re.escape(p) for p in re.split(f"({PLACEHOLDER})", text)))
            if any(rx.fullmatch(n) for n in names):
                return True
    return False


def _pins_hit(fact, key, s) -> bool:
    if not s.data_text:
        return False
    for name in {n for n in (fact.name, fact.full_name, key[0]) if n}:
        if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", s.data_text):
            return True
    return False


_DISPATCH = {"getattr", "generic", "verb", "method", "http_method"}


def _method_hit(method: str, s) -> bool:
    """The test drives THIS verb: ``.patch(``, a ``"patch"`` table entry, or a dynamic ``getattr(client, verb)``."""
    if method == "*":
        return True
    m = method.lower()
    return m in s.idents or m in {c.lower() for c in s.consts} or bool(s.idents & _DISPATCH)


def relation(key, fact, node_id: str, skip: set):
    """Return how the cited test references the surface ("name", "path", "view", "service", "command", "pins"), or None."""
    s = scan(node_id)
    if not s.found:
        return None
    if fact is None:
        return "name" if key[0] in s.consts else None
    if fact.kind == "http":
        if _method_hit(key[1], s):
            if _name_hit(fact, s.consts):
                return "name"
            if _path_hit(fact.route or "", s.consts) or _cover_hit(fact.route or "", s.consts):
                return "path"
            if (fact.views - skip) & s.idents:
                return "view"
        if (fact.idents - skip) & (s.idents | s.consts):
            return "service"
    elif fact.kind == "command":
        token = fact.command
        if token in s.consts or token in s.idents or any(i == token or i.endswith(f".{token}") for i in s.imports):
            return "command"
        if (fact.idents - skip) & (s.idents | s.consts):
            return "service"
    else:  # /control/ admin action: the action name AND the model/admin it belongs to (action names are generic words)
        scoped = bool((fact.views - skip) & s.idents) or any(fact.full_name in c for c in s.consts)
        if scoped and (fact.action in s.consts or fact.action in s.idents):
            return "control"
        if (fact.idents - skip) & (s.idents | s.consts):
            return "service"
    return "pins" if _pins_hit(fact, key, s) else None


def is_dynamic_sweep(node_id: str) -> bool:
    return bool(scan(node_id).idents & _SWEEP_IDENTS)


def load_allowlist() -> list:
    return json.loads((HERE / "citation_allowlist.json").read_text(encoding="utf-8"))


def allowlisted(key, node_id: str, allowlist) -> bool:
    label = f"{key[0]} {key[1]}"
    for item in allowlist:
        if item["node"] == node_id and (item.get("routes", "*") == "*" or label in item["routes"]):
            return True
    return False


def suspects(registry, owner, facts, allowlist):
    """[(module, key, cell, node, why)] for every citation that does not reference its route and is not allowlisted."""
    skip = ubiquitous(facts)
    out = []
    for key, cell, node in citations(registry):
        if relation(key, facts.get(key), node, skip):
            continue
        if allowlisted(key, node, allowlist):
            continue
        why = "test not found" if not scan(node).found else ("dynamic sweep" if is_dynamic_sweep(node) else "no reference")
        out.append((owner.get(key, "?"), key, cell, node, why))
    return out


def relation_counts(registry, facts) -> Counter:
    """How the relevant citations relate to their route (transparency: how many rest on "service" or "pins")."""
    skip = ubiquitous(facts)
    return Counter(relation(k, facts.get(k), n, skip) or "none" for k, _c, n in citations(registry))


def counts(found):
    table: dict = {}
    for module, _key, cell, _node, _why in found:
        row = table.setdefault(module, {})
        kind = cell.split(":", 1)[0]
        row[kind] = row.get(kind, 0) + 1
        row["total"] = row.get("total", 0) + 1
    return table


def format_counts(table) -> str:
    lines = [f"{'module':<22}{'states':>8}{'roles':>7}{'tenancy':>9}{'total':>7}"]
    sums = Counter()
    for module in sorted(table):
        r = table[module]
        lines.append(f"{module:<22}{r.get('states', 0):>8}{r.get('roles', 0):>7}{r.get('tenancy', 0):>9}{r['total']:>7}")
        sums.update(r)
    lines.append(f"{'ALL':<22}{sums['states']:>8}{sums['roles']:>7}{sums['tenancy']:>9}{sums['total']:>7}")
    return "\n".join(lines)
