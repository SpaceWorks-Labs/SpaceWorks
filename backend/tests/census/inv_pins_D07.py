"""D07 inventory programme: which generated probe cases are PINNED (proven green by a recorded run).

A guard hook may only credit a case that an executed probe passed. `inv_pins_D07.json` is written by
`python -m tests.census.inv_record_D07` from the log of a qualification run (never by hand). While the
pytest option `--inv-qualify=<lane|all>` names a lane (see `qualifying`) the probe modules parametrize every eligible case of
that lane so a run can qualify it; without the option only pinned cases are parametrized, so the regular suite re-proves each pin.
"""
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
PINS_PATH = HERE / "inv_pins_D07.json"  # the generator tranche; a lane records into inv_pins_lane_<x>_D07.json (inv_record --shard)
SEP = "@@"
KINDS = ("control", "protocol", "tenantless", "slots", "gate", "serializer")


QUALIFY = frozenset()  # set by conftest.pytest_configure from `--inv-qualify=<lane[,lane...]|all>`; empty = pinned mode


def set_qualify(value):
    """Record the per-invocation `--inv-qualify` option (decision 1105): lane letters, comma separated, or `all`."""
    global QUALIFY
    QUALIFY = frozenset(part.strip() for part in (value or "").split(",") if part.strip())


@lru_cache(maxsize=1)
def lane_apps():
    """{lane letter: apps it claims}, read STATICALLY (no import, so no cycle) from the `APPS` / `LANE_APPS` / `MINE` literals
    of the lane's `inv_lane_<x>_*` and `test_inv_lane_<x>_*` files. An app may be claimed by more than one lane."""
    import ast
    import re
    owned = {}
    for path in sorted(HERE.glob("*inv_lane_*_D07.py")):
        match = re.search(r"inv_lane_([a-z])_", path.name)
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {"APPS", "LANE_APPS", "MINE"}
                                                     for t in node.targets)):
                owned.setdefault(match.group(1), set()).update(
                    item.value for item in ast.walk(node.value) if isinstance(item, ast.Constant) and isinstance(item.value, str))
    return owned


def qualifying(app=None, lane=None):
    """Decision 1105: qualification is a PER-INVOCATION pytest option, never a file. `--inv-qualify=b` (or `b,c`, or `all`).

    A case qualifies only when the option is `all`, names the case's own lane (`lane="b"`, from a lane's own probe), or names a
    lane that owns its app (`app="events"`, from a shared probe: `lane_apps`). With no option nothing qualifies (pinned mode).
    The `inv_qualify*.flag` files are INERT: they are kept only because the test slots overwrite files and never delete them,
    and nothing reads them, so a lane waiting in the queue with its flag `on` can no longer parametrize anyone else's cases."""
    if "all" in QUALIFY:
        return True
    if lane is not None:
        return lane in QUALIFY
    return app is not None and any(letter in QUALIFY for letter, apps in lane_apps().items() if app in apps)


@lru_cache(maxsize=1)
def _pins():
    merged = {}
    for path in sorted(HERE.glob("inv_pins*D07.json")):
        for kind, entries in json.loads(path.read_text(encoding="utf-8")).items():
            merged.setdefault(kind, []).extend(entries)
    return merged


def pinned(kind):
    assert kind in KINDS, kind
    return frozenset(_pins().get(kind, ()))


def case_id(op, *extra):
    """Stable text id of an operation (+ slot): `name@@METHOD@@path[@@slot]`; the pytest id and the pin (admin regex paths hold `|`)."""
    return SEP.join((op.name, op.method, op.path, *extra))


def select(kind, eligible, ident):
    """Cases to parametrize: an eligible case whose owning lane is qualifying (or the global flag is on), else only pinned ones."""
    from tests.census.inv_open_sets_D07 import app_of
    keep = pinned(kind)
    return [item for item in eligible
            if ident(item) in keep or qualifying(app=app_of(item[0] if isinstance(item, tuple) else item))]


def keys_of(kind):
    """Operation keys (name, method, path) of every pinned case of a kind (slot suffix dropped)."""
    return {tuple(entry.split(SEP)[:3]) for entry in pinned(kind)}


def slot_pairs():
    """(operation key, selector) of every pinned slot case: the exact shape of GENERATED_PATH_CASES."""
    return {(tuple(parts[:3]), parts[3]) for parts in (entry.split(SEP) for entry in pinned("slots"))}


def relation_pairs():
    """(serializer, path) of every pinned response-only relation: the exact shape of bound_runtime_relations()."""
    return {tuple(entry.split("|", 1)) for entry in pinned("serializer")}


def operation_keys():
    """Operations credited with a STRONG protocol/tenant/object adapter (control, protocol, tenantless, slots)."""
    return keys_of("control") | keys_of("protocol") | keys_of("tenantless") | keys_of("slots")


def public_gate_keys():
    """Decision 1081(1): tier B (the anonymous admission-gate probe) is an obligation-5 adapter ONLY for an operation whose
    gate is open (AllowAny or a signed-token / public permission). A route declaring an authenticated permission needs a real
    authenticated probe, so its gate pin credits nothing here."""
    from tests.census.inv_open_sets_D07 import permission_names
    from tests.census.inventory_census_D07 import operations
    from tests.census.test_inv_gate_D07 import AUTHENTICATED
    declared = {op.key: set(permission_names(op)) for op in operations(api_only=False)}
    return {key for key in gate_keys() if declared.get(key) and ("AllowAny" in declared[key] or not declared[key] & AUTHENTICATED)}


def gate_keys():
    """Operations credited only with the admission-gate adapter (tier B, reported separately)."""
    return keys_of("gate")
