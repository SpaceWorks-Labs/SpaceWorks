"""Shard loader of the D07 inventory programme: parallel lanes add files, never edit shared ones.

A lane owns files named `inv_lane_<letter>_<NN>_D07.py` in tests/census/ (its shard prefix is `inv_lane_<letter>_`). Each
shard may export any of these names; this module merges them across shards, so a lane's whole contribution is its own
new files:

    BUILDERS                 list of fn(operation, world) -> path bindings   (state built by the real writers)
    FACTS                    list of fn(operation, world) -> body facts       (valid values the sampler cannot derive)
    SOURCE_INPUT_HTTP_CASES  {(file, line, key): "<proving test id>"}         (obligation 3, executed adapters only)
    SOURCE_INPUT_EXEMPTIONS  {(file, line, key): "one-line reason"}           (obligation 3, reviewed N/A)
    OPERATION_EXEMPTIONS     {operation key: "one-line reason"}               (obligation 5, reviewed N/A)
    RELATED_DECLARATIONS     {(file, line, constructor)}                      (obligation 2: declarations an executed probe exercised)
    RUNTIME_RELATIONS        {(qualified serializer, path)}                   (obligation 4: relations an executed probe exercised)
    PIN_TESTS                {test file name: pin kind}                       (lane-owned probe files `inv_record_D07` reads, beside the six
                                                                              standard ones; a passing case is pinned under that kind)
    SLOT_PAIRS               {(operation key, selector)}                      (obligation 1/5/6: slots an executed, pinned probe proved;
                                                                              unioned into GENERATED_PATH_CASES, which feeds all three)
    SLOT_ORACLE_OVERRIDES    {(operation key, selector): (foreign, missing, "file:line")}  (a reviewed per-route answer pair, 1081(2))
    CHILD_LOOKUP_ROUTES      {route name}                                     (identical-404 child routes outside MODEL_LOOKUPS; the oracle honours it)

Importing a shard must not touch the database. A duplicate key across two shards is an error (no silent override).
"""
import importlib
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def shards():
    return tuple(importlib.import_module("tests.census." + path.stem) for path in sorted(HERE.glob("inv_lane_*_D07.py")))


def merged(name):
    result = {}
    for module in shards():
        for key, value in getattr(module, name, {}).items():
            assert key not in result, ("Duplicate " + name + " key across inventory shards", key)
            result[key] = value
    return result


def listed(name):
    return [item for module in shards() for item in getattr(module, name, ())]


def merged_set(name):
    result = set()
    for module in shards():
        result |= set(getattr(module, name, ()))
    return result


def builders():
    return listed("BUILDERS")


def facts_for(operation, world):
    values = {}
    for fact in listed("FACTS"):
        values.update(fact(operation, world))
    return values


def _answer(value):
    """`"404 not_found"` or `(404, "not_found")` -> `(404, "not_found")`."""
    if isinstance(value, str):
        status, code = value.split(" ", 1)
        return int(status), code
    return tuple(value)


def normalise_override(key, value):
    """One shard entry -> `((operation key, selector, transport or None), (foreign answer, missing answer, "file:line"))`.

    Key shapes: `(operation key, selector)` (both transports; lanes A, B, C) and `(operation key, selector, transport)` (lane D).
    Value shapes: a dict `{"foreign", "missing", "source"}` (lane A), a triple `(foreign, missing, source)` (lanes B, C), or a
    pair `(one answer, source)` where the same answer holds for the foreign AND the missing value (lane D). An answer is a
    `(status, code)` tuple or the text `"<status> <code>"`."""
    transport = key[2] if len(key) == 3 else None
    if isinstance(value, dict):
        foreign, missing, source = value["foreign"], value["missing"], value["source"]
    elif len(value) == 3:
        foreign, missing, source = value
    else:
        foreign = missing = value[0]
        source = value[1]
    return (key[0], key[1], transport), (_answer(foreign), _answer(missing), source)


def slot_oracle_overrides():
    """`{(operation key, selector, transport or None): ((foreign), (missing), "file:line")}` over every shard.

    A shard's table is its `SLOT_ORACLE_OVERRIDES` export, plus the result of an `overrides()` function when it has one (lane A
    builds its table lazily, because its operation keys need the URL resolver). All shapes go through `normalise_override`."""
    result = {}
    for module in shards():
        table = dict(getattr(module, "SLOT_ORACLE_OVERRIDES", {}) or {})
        if callable(getattr(module, "overrides", None)):
            table.update(module.overrides())
        for key, value in table.items():
            normal_key, normal = normalise_override(key, value)
            assert normal_key not in result, ("Duplicate SLOT_ORACLE_OVERRIDES key across inventory shards", normal_key)
            result[normal_key] = normal
    return result


def slot_override(op_key, selector, transport):
    """The reviewed answer pair for this slot and transport, a transport-specific entry winning over a both-transport one."""
    table = slot_oracle_overrides()
    return table.get((op_key, selector, transport)) or table.get((op_key, selector, None))


def child_lookup_routes():
    """Route names a shard declares as looking a child up INSIDE the already-authorized home makerspace (they are not in the
    product `origin_scope_routes.MODEL_LOOKUPS`, which this harness never edits): a foreign and a missing id both answer the
    canonical 404 `not_found` on the native transport too. `oracles_census_D07.foreign_answer` honours this set."""
    return merged_set("CHILD_LOOKUP_ROUTES")
