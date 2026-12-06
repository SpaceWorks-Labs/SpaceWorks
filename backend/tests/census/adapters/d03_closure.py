"""Mechanism certificates for the D03 closure (CENSUS-D03-CLOSE, decision 670).

Every certificate is re-derived from source on each run; none reads a name, path or
comment. An edit that breaks the premise drops the site back to uncertified.

  fresh_row_insert         INSERT of a new row (`Model(...).save()`, `Model.objects.create`, `bulk_create`)
                           in a function that neither reads that table to decide admission nor names a
                           capacity-style quantity. No existing row is read-modified-written, so there is
                           no lost update; a duplicate is refused by whatever constraint the table has.
  unique_key_get_or_create `get_or_create` / `update_or_create` whose lookup keywords cover a complete
                           unconditional unique key of the (single, repo-defined) model: a concurrent
                           loser hits the constraint and Django re-reads (get_or_create) or re-locks
                           (update_or_create), so exactly one row exists.
  in_memory_update         `.update(...)` on a local bound only to a dict/mapping expression: not a
                           database write.
They do not certify caller-level admission across tables, or the loser's error mapping.
"""
import ast
import re

from tests.census.adapters.d03_unique_keys import keys_of, model_index
from tests.census.source_census_D03 import dotted

CAPACITY = {"capacity", "quota", "seat", "seats", "slot", "slots", "remaining", "available", "availability",
            "limit", "limits", "max", "overlap", "overlaps", "conflict", "conflicts", "waitlist", "stock",
            "balance", "reserved", "reserve", "headroom", "budget", "full", "exceeds", "exceeded"}
# Unique keys of third-party models the repo inserts into (read from the pinned library sources).
EXTERNAL_KEYS = {"BlacklistedToken": [frozenset({"token"})], "OutstandingToken": [frozenset({"jti"})]}
READS = {"exists", "count", "aggregate", "get", "first", "last", "select_for_update", "iterator"}
INSERTS = {"create", "acreate", "bulk_create", "abulk_create"}
MODEL_RECEIVER = re.compile(r"^(\w+)\.objects(?:\.using\(['\"]default['\"]\))?$")
SELF_NAMES = {"cls", "self"}
DICTLIKE = (ast.Dict, ast.DictComp)


def stores(owner, name):
    return [n for n in ast.walk(owner) if isinstance(n, ast.Name) and n.id == name
            and isinstance(n.ctx, (ast.Store, ast.Del))]


def constructed_class(value):
    """Class name when `value` is a bare constructor call `Name(...)`/`mod.Name(...)` of a repo model."""
    if not isinstance(value, ast.Call):
        return None
    name = dotted(value.func).rsplit(".", 1)[-1]
    return name if name in model_index() and keys_of(name) is not None else None


def reads_table(owner, root):
    """Any read of `root` (e.g. `Thing.objects`) in the function: the check-then-insert shape."""
    for node in ast.walk(owner):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in READS:
            text = dotted(node.func.value)
            if root and (text == root or text.startswith(root + ".")):
                return True
    return False


def words(identifier):
    return {w.lower() for w in re.findall(r"[A-Za-z][a-z]*|[A-Z]+(?![a-z])", identifier.replace("_", " "))}


AGGREGATES = {"exists", "count", "aggregate", "annotate"}


def aggregates(owner):
    """`.exists()/.count()/.aggregate()` anywhere: a check-then-insert decision on some table."""
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in AGGREGATES
               or isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in {"Sum", "Count", "Max", "Min"}
               for n in ast.walk(owner))


def names_capacity(owner):
    """Capacity-style vocabulary in an IDENTIFIER (name, attribute or keyword), never in strings or comments."""
    for node in ast.walk(owner):
        identifier = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute)             else node.arg if isinstance(node, ast.keyword) and node.arg else None
        if identifier and words(identifier) & CAPACITY:
            return True
    return False


def fresh_save(site):
    if site.kind != "save" or not site.receiver.isidentifier():
        return False
    name, owner = site.receiver, site.owner
    assigns = [n for n in ast.walk(owner) if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    if len(assigns) != 1 or len(stores(owner, name)) != 1:
        return False
    cls = constructed_class(assigns[0].value)
    if cls is None or any(k.arg in {"pk", "id"} or k.arg is None for k in assigns[0].value.keywords):
        return False
    if any(isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in {"pk", "id"}
           and dotted(n.value) == name for n in ast.walk(owner)):
        return False
    if any(k.arg == "force_update" for k in site.node.keywords):
        return False
    from tests.census.proof_census_D03 import dominates
    if not dominates(assigns[0], site.node, site.parents):
        return False
    return not (reads_table(owner, f"{cls}.objects") or names_capacity(owner) or aggregates(owner))


def fresh_create(site):
    if site.kind not in INSERTS:
        return False
    match = MODEL_RECEIVER.match(site.receiver)
    if match:
        root = f"{match.group(1)}.objects"
    else:
        # Related manager / queryset receiver: insert through a relation. Same read guard on that receiver.
        root = site.receiver
        if not root or "." not in root or re.search(r"\b(select_for_update|filter|exclude|get)\b", root):
            return False
    return not (reads_table(site.owner, root) or names_capacity(site.owner) or aggregates(site.owner))


def unique_lookup(site):
    if site.kind not in {"get_or_create", "update_or_create"}:
        return False
    match = MODEL_RECEIVER.match(site.receiver)
    if not match:
        return False
    keys = keys_of(match.group(1))
    if not keys:
        return False
    lookup = set()
    for keyword in site.node.keywords:
        if keyword.arg is None:
            return False
        if keyword.arg in {"defaults", "create_defaults"}:
            continue
        if "__" in keyword.arg and not keyword.arg.endswith("__exact"):
            return False
        base = keyword.arg.removesuffix("__exact")
        lookup |= {base, base.removesuffix("_id")}
    return "pk" in lookup or any(key <= lookup for key in keys)


def in_memory_update(site):
    if site.kind != "update" or not site.receiver.isidentifier():
        return False
    name, owner = site.receiver, site.owner
    assigns = [n for n in ast.walk(owner) if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    if not assigns or len(assigns) != len(stores(owner, name)):
        return False
    return all(isinstance(a.value, DICTLIKE) or (
        isinstance(a.value, ast.Call) and dotted(a.value.func) in {"dict", "OrderedDict", "defaultdict"})
        for a in assigns)


def transition_cas(site):
    """One UPDATE whose WHERE equality-guards a written column that the same statement moves to a provably
    different value: only one of N identical competing statements can match, so the whole write set (every
    column in that statement) is applied at most once per transition. Needs a plain `Model.objects` root, the
    default database and no `**` expansion; the affected-row handling of the loser is not claimed."""
    from tests.census.adapters.d03_families import distinct
    from tests.census.proof_census_D03 import default_database, queryset_chain
    func = site.node.func
    if site.kind not in {"update", "aupdate"} or not default_database(site.node) or not isinstance(func, ast.Attribute):
        return False
    if any(k.arg is None for k in site.node.keywords) or ".using(" in ast.unparse(func.value):
        return False
    chain = list(queryset_chain(func.value))
    if not chain or not (isinstance(chain[-1].func.value, ast.Attribute) and chain[-1].func.value.attr == "objects"):
        return False
    written = {k.arg: k.value for k in site.node.keywords}
    guarded = set()
    for call in chain:
        if call.func.attr != "filter" or call.args or any(k.arg is None for k in call.keywords):
            continue
        for key in call.keywords:
            field = key.arg.removesuffix("__in")
            if field in written and distinct(site, key.arg, key.value, written[field]):
                guarded.add(field)
    # A guard on ONE column makes only that column's transition once-only: another writer can still change an
    # unguarded sensitive column between the caller's read and this statement, so every sensitive column the
    # statement writes must itself be guarded (CENSUS-D03-R10; test_choices partial-multifield premise).
    return bool(guarded) and bool(site.fields) and all(f in guarded for f in site.fields)


def sql_text(node):
    """Literal text of a statement argument: str constants, f-string literal parts ({} for holes), `SQL('..')`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.Call) and dotted(node.func).rsplit(".", 1)[-1] == "SQL" and len(node.args) == 1:
        return sql_text(node.args[0])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return sql_text(node.func.value)  # `SQL('GRANT ... {}').format(Identifier(..))`: psycopg quotes the holes
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = sql_text(node.left), sql_text(node.right)
        return left + right if left is not None and right is not None else None
    return None


SQL_CLASSES = {
    "read_only_select": ("SELECT", "SHOW", "EXPLAIN"),
    "catalog_ddl": ("GRANT", "REVOKE", "ALTER", "CREATE", "DROP", "COMMENT", "REINDEX", "ANALYZE", "VACUUM", "SET", "RESET"),
    "row_delete": ("DELETE", "TRUNCATE"),
    "plain_insert": ("INSERT",),
}


def statement_class(site):
    """Verb class of a cursor statement whose leading text is literal. A statement is never read-modify-written
    by the application: SELECT reads; GRANT/REVOKE/ALTER/CREATE/DROP are PostgreSQL catalog operations that the
    server serialises and that set a fixed target state; DELETE removes rows without deriving a value from a
    read; INSERT (no ON CONFLICT / RETURNING-driven logic) adds independent rows."""
    if site.kind not in {"execute", "executemany"} or not site.node.args:
        return None
    text = sql_text(site.node.args[0])
    if text is None:
        return None
    words_ = text.strip().lstrip("(").split(None, 1)
    verb = (words_[0] if words_ else "").upper()
    body = text.upper()
    for name, verbs in SQL_CLASSES.items():
        if verb in verbs:
            if name == "plain_insert" and ("ON CONFLICT" in body or "RETURNING" in body):
                return None
            if name == "read_only_select" and re.search(r"\b(INSERT|UPDATE|DELETE)\b", re.sub(r"FOR\s+(NO\s+KEY\s+)?UPDATE", "", body)):
                return None
            return name
    return None


def closure_certificate(site):
    cls = statement_class(site)
    if cls:
        return f"sql_{cls}"
    if transition_cas(site):
        return "transition_cas_update"
    if in_memory_update(site):
        return "in_memory_update"
    if unique_lookup(site):
        return "unique_key_get_or_create"
    if fresh_save(site) or fresh_create(site):
        return "fresh_row_insert"
    return None

