"""Family certificates for D03, derived from source and tied to a named race test.

A family certificate is issued only when the site's exact AST/model pattern is
the pattern a family race test exercises with two PostgreSQL sessions. Nothing
here inspects names, paths or comments to excuse a site. Anything not matching
stays an ordinary uncertified site; the missing fact is reported by `missing`.

Families (id -> proven fact -> race test in test_families_census_D03.py):
  locked_queryset_loop  rows of `for r in Model.objects...select_for_update()`
                        are locked inside the same atomic block that saves `r`.
  get_or_create_unique  `get_or_create` whose lookup covers an unconditional
                        unique key: the database serialises the one insert.
  insert_unique_key     `create` of a row whose kwargs cover an unconditional
                        unique key, with no read-then-insert of that model and
                        no capacity vocabulary in the function: one winner.
  cas_update_guard      `.filter(f=<old>[, ...]).update(f=<new>)`: every written
                        sensitive column is equality/`__in` guarded in the same
                        single UPDATE statement and the new value provably differs
                        from the guard (literals, or `x` vs `x +/- k`), so the second session re-evaluates the WHERE.
  fresh_row_in_atomic   `.save()` of a row constructed/created (no explicit pk)
                        earlier in the same atomic block: other sessions cannot
                        see it before commit, so there is no concurrent writer.
  insert_plain          `create` into a model with no unique key, exclusion
                        constraint or check-then-act in the function: two
                        independent rows, no shared state is read or written.
Limits: no certificate claims aggregate admission, trigger-maintained counters
or caller-owned transactions; such functions are excluded by the vocabulary and
read-of-same-model rules and keep a named gap.
"""
import ast
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from tests.census.source_census_D03 import census, dotted

# Words that mean the function decides admission against a bound or an aggregate.
ADMISSION_TOKENS = (".count(", ".exists(", "aggregate(", "Sum(", "Count(", "capacity", "quota", "limit",
                    "seat", "slot", "available", "remaining", "max_", "overlap", "conflict", "already")
TRANSFORMS_OK = {"all", "filter", "exclude", "order_by", "select_related", "prefetch_related",
                 "only", "defer", "distinct"}


@dataclass(frozen=True)
class Family:
    key: str
    test: str  # function name in test_families_census_D03.py
    pattern: str


FAMILIES = {f.key: f for f in (
    Family("locked_queryset_loop", "test_locked_loop_serialises_two_sessions",
           "for row in Model.objects.<transforms>.select_for_update(): row.save()/update inside one atomic block"),
    Family("get_or_create_unique", "test_get_or_create_unique_has_one_creator",
           "Model.objects.get_or_create(<lookup covering a unique key>) with no capacity logic"),
    Family("insert_unique_key", "test_insert_unique_key_has_one_winner",
           "Model.objects.create(<kwargs covering a unique key>), no read of Model in the function"),
    Family("cas_update_guard", "test_cas_update_guard_has_one_winner",
           "Model.objects.filter(f=old).update(f=new) with every written sensitive column guarded"),
    Family("fresh_row_in_atomic", "test_fresh_row_is_invisible_until_commit",
           "row = Model(...)/Model.objects.create(...) then row.save() in the same atomic block"),
    Family("insert_plain", "test_insert_plain_rows_are_independent",
           "Model.objects.create(...) into a model with no unique key / exclusion constraint, no read of Model"),
)}


def kwarg(call, name):
    return next((k.value for k in call.keywords if k.arg == name), None)


def true(node):
    return isinstance(node, ast.Constant) and node.value is True


@lru_cache(maxsize=1)
def model_index():
    trees, _, _ = census()
    index = defaultdict(list)
    for path, tree in trees.items():
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            unique, bad = [], False
            for node in cls.body:
                value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
                target = (node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None))
                if isinstance(value, ast.Call) and isinstance(target, ast.Name):
                    kind = dotted(value.func).rsplit(".", 1)[-1]
                    if true(kwarg(value, "unique")) or true(kwarg(value, "primary_key")) or kind == "OneToOneField":
                        unique.append(frozenset([target.id]))
                if isinstance(node, ast.ClassDef) and node.name == "Meta":
                    for meta in node.body:
                        if not isinstance(meta, ast.Assign) or not isinstance(meta.targets[0], ast.Name):
                            continue
                        name, value = meta.targets[0].id, meta.value
                        if name == "unique_together":
                            rows = value.elts if isinstance(value, (ast.List, ast.Tuple)) else []
                            rows = rows if rows and all(isinstance(r, (ast.List, ast.Tuple)) for r in rows) else [value]
                            for row in rows:
                                if isinstance(row, (ast.List, ast.Tuple)) and all(isinstance(x, ast.Constant) for x in row.elts):
                                    unique.append(frozenset(x.value for x in row.elts))
                        if name == "constraints" and isinstance(value, (ast.List, ast.Tuple)):
                            for item in value.elts:
                                label = dotted(item.func).rsplit(".", 1)[-1] if isinstance(item, ast.Call) else ""
                                if label == "UniqueConstraint" and kwarg(item, "condition") is None:
                                    fields = kwarg(item, "fields")
                                    if isinstance(fields, (ast.List, ast.Tuple)) and all(
                                            isinstance(x, ast.Constant) for x in fields.elts):
                                        unique.append(frozenset(x.value for x in fields.elts))
                                elif label == "UniqueConstraint":
                                    pass  # partial unique: not an unconditional key
                                elif label in {"ExclusionConstraint", "CheckConstraint"}:
                                    bad = True
            index[cls.name].append((path, unique, bad, cls))
    return index


def model_of(site):
    func = site.node.func
    if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Attribute)
            and func.value.attr == "objects" and isinstance(func.value.value, ast.Name)):
        return None
    rows = model_index().get(func.value.value.id, [])
    return rows[0] + (func.value.value.id,) if len(rows) == 1 else None


def default_db(site):
    if any(k.arg in {"using"} or k.arg is None for k in site.node.keywords):
        return False
    return ".using(" not in ast.unparse(site.node.func)


def reads_model(site, name):
    """True when `name` appears anywhere in the function beyond the single write/constructor."""
    seen = [n for n in ast.walk(site.owner) if isinstance(n, ast.Name) and n.id == name]
    return len(seen) != 1


def admission_words(site):
    text = ast.unparse(site.owner)
    return [t for t in ADMISSION_TOKENS if t in text]


def insert_shape(site, family):
    found = model_of(site)
    if found is None or not default_db(site) or site.kind not in {"create", "get_or_create"}:
        return False
    _, unique, bad, _, name = found
    if bad or reads_model(site, name) or admission_words(site):
        return False
    lookup = {k.arg for k in site.node.keywords if k.arg and k.arg != "defaults"}
    if any(k.arg is None for k in site.node.keywords):
        return False
    covered = any(u <= lookup for u in unique)
    if family == "get_or_create_unique":
        return site.kind == "get_or_create" and covered
    if family == "insert_unique_key":
        return site.kind == "create" and covered
    return site.kind == "create" and not unique


def locked_loop(site):
    from tests.census.adapters.d03_locks import LockSources, QUERY
    from tests.census.proof_census_D03 import atomic_scope, default_database
    if site.kind not in {"save", "update", "save_stock_change"} or not default_database(site.node):
        return False
    if not site.receiver.isidentifier() or atomic_scope(site.node, site) is None:
        return False
    node, loop = site.node, None
    while node in site.parents and node is not site.owner:
        node = site.parents[node]
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == site.receiver:
            loop = node
            break
    if loop is None or atomic_scope(loop, site) is not atomic_scope(site.node, site):
        return False
    iterable = loop.iter
    if isinstance(iterable, ast.Call) and dotted(iterable.func) in {"list", "tuple"} and len(iterable.args) == 1:
        iterable = iterable.args[0]
    root = site.owner
    while root in site.parents:
        root = site.parents[root]
    if LockSources({site.path: root}).expression(iterable, site.path, root, site.owner) != QUERY:
        return False
    for stmt in ast.walk(loop):
        if isinstance(stmt, ast.Name) and stmt.id == site.receiver and isinstance(stmt.ctx, (ast.Store, ast.Del)) \
                and stmt is not loop.target:
            return False
    return True


def distinct(site, key, guard, written):
    """Provable that the guard cannot equal the written value (else the UPDATE could be a no-op)."""
    from tests.census.adapters.d03_constants import UNKNOWN, literal
    if key.endswith("__in"):
        if not isinstance(guard, (ast.List, ast.Tuple, ast.Set)):
            return False
        members, value = [literal(site, e) for e in guard.elts], literal(site, written)
        return bool(members) and value is not UNKNOWN and all(
            m is not UNKNOWN and type(m) is type(value) and m != value for m in members)
    before, after = literal(site, guard), literal(site, written)
    if before is not UNKNOWN and after is not UNKNOWN:
        return type(before) is type(after) and before != after
    for moved, base in ((written, guard), (guard, written)):
        if (isinstance(moved, ast.BinOp) and isinstance(moved.op, (ast.Add, ast.Sub))
                and isinstance(moved.right, ast.Constant) and type(moved.right.value) is int
                and moved.right.value != 0 and ast.unparse(moved.left) == ast.unparse(base)):
            return True
    return False


def cas_update_guard(site):
    """Every written sensitive column is guarded, in the SAME UPDATE, by a provably different value."""
    from tests.census.proof_census_D03 import default_database, queryset_chain
    func = site.node.func
    if site.kind not in {"update", "aupdate"} or "<dynamic>" in site.fields or not default_database(site.node):
        return False
    if not isinstance(func, ast.Attribute) or any(k.arg is None for k in site.node.keywords):
        return False
    chain = list(queryset_chain(func.value))
    if not chain or ".using(" in ast.unparse(func.value):
        return False
    root = chain[-1].func.value
    if not (isinstance(root, ast.Attribute) and root.attr == "objects"):
        return False
    guards = {}
    for call in chain:
        if call.func.attr == "filter":
            if any(k.arg is None for k in call.keywords) or call.args:
                return False
            for key in call.keywords:
                guards[key.arg.removesuffix("__in")] = (key.arg, key.value)
    written = {k.arg: k.value for k in site.node.keywords}
    return bool(site.fields) and all(
        f in guards and distinct(site, guards[f][0], guards[f][1], written[f]) for f in site.fields)


def fresh_row(site):
    from tests.census.proof_census_D03 import atomic_scope, default_database, dominates
    if site.kind not in {"save", "asave"} or not site.receiver.isidentifier() or not default_database(site.node):
        return False
    scope = atomic_scope(site.node, site)
    if scope is None:
        return False
    stores = [n for n in ast.walk(site.owner) if isinstance(n, ast.Name) and n.id == site.receiver
              and isinstance(n.ctx, (ast.Store, ast.Del))]
    assigns = [n for n in ast.walk(site.owner) if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and n.targets[0].id == site.receiver]
    if len(stores) != 1 or len(assigns) != 1 or not isinstance(assigns[0].value, ast.Call):
        return False
    assign, call = assigns[0], assigns[0].value
    if atomic_scope(assign, site) is not scope or not dominates(assign, site.node, site.parents):
        return False
    if any(k.arg in {"pk", "id"} or k.arg is None for k in call.keywords) or call.args:
        return False
    func = call.func
    if isinstance(func, ast.Attribute) and func.attr == "create" and isinstance(func.value, ast.Attribute)             and func.value.attr == "objects" and isinstance(func.value.value, ast.Name):
        name = func.value.value.id
        return len(model_index().get(name, [])) == 1 and ".using(" not in ast.unparse(func)
    if isinstance(func, ast.Name):
        # `Model(...)` then save() IS the insert: it must meet the insert rules (no admission, no read-then-insert).
        rows = model_index().get(func.id, [])
        return (len(rows) == 1 and not rows[0][2] and not reads_model(site, func.id)
                and not admission_words(site))
    return False


def family_certificate(site):
    if locked_loop(site):
        return "locked_queryset_loop"
    if cas_update_guard(site):
        return "cas_update_guard"
    if fresh_row(site):
        return "fresh_row_in_atomic"
    for key in ("get_or_create_unique", "insert_unique_key", "insert_plain"):
        if insert_shape(site, key):
            return key
    return None


def missing(site):
    """The named fact still missing for a site no family covers."""
    if site.kind in {"create", "get_or_create", "update_or_create", "bulk_create"}:
        found = model_of(site)
        if found is None:
            return "model not resolvable from `Model.objects.<insert>` (injected manager, related manager or ambiguous class)"
        if admission_words(site):
            return "function has capacity/aggregate vocabulary: admission proof needed"
        if reads_model(site, found[4]):
            return "function reads the same model before inserting (check-then-act window)"
        return "model carries an exclusion/check constraint, or lookup does not cover a unique key"
    if site.kind in {"save", "update", "save_stock_change"}:
        return "no same-row lock, CAS, F-expression or locked-loop proof: caller-owned lock or lost-update window"
    return "raw SQL / bulk write needs its own proof"
