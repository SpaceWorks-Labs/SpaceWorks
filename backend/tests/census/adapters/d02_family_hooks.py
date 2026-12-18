"""Merge every lane's d02_family_<lane>.py maps; the longest matching route prefix wins.

Each family module may declare, all optional and keyed by route-template prefix:

``HOOKS``       {prefix: builder(world, operation, actor)} prepares state before the request.
``VALUES``      {prefix: values} supplies body facts only the prepared state knows (sampled ids, fingerprints).
                ``values`` is a callable ``(world, operation, serializer, bindings) -> dict`` or a plain
                ``{field: value}`` dict. ``d02_domain_inputs.values_for`` merges it OVER its default facts
                (the family's keys win, every other key keeps the default) and still keeps declared fields only.
``HOOKS_FIRST`` iterable of HOOKS prefixes whose builder must run BEFORE the default ``for_operation`` seed.
``NO_SEED``     iterable of HOOKS_FIRST prefixes whose route must NOT get the default seed at all (its builder makes
                every row itself, e.g. a member who must still have no reimbursement request).

Ordering (``d02_workflow_worlds.for_operation``): default seed first, then the matching hook (the historical
order, which lane A relies on). A prefix listed in ``HOOKS_FIRST`` runs its builder first; a builder that then
calls ``for_operation`` itself gets the default seed at that point, and otherwise the seed runs right after it.
While any builder is running, nested ``run``/``run_first`` calls are no-ops, so ``for_operation`` is re-entrant.
Each map rejects a prefix claimed by two lanes.
"""
import importlib
from pathlib import Path

_MAPS = None
_ACTIVE = []


def _maps():
    global _MAPS
    if _MAPS is None:
        merged = {"HOOKS": {}, "VALUES": {}}
        first, bare = set(), set()
        for path in sorted(Path(__file__).parent.glob("d02_family_*.py")):
            if path.stem == Path(__file__).stem:
                continue
            module = importlib.import_module(f"{__package__ or 'tests.census.adapters'}.{path.stem}")
            for name, target in merged.items():
                for prefix, entry in getattr(module, name, {}).items():
                    assert prefix not in target, f"{prefix} is claimed by two D02 family lanes ({name})"
                    target[prefix] = entry
            first.update(getattr(module, "HOOKS_FIRST", ()))
            bare.update(getattr(module, "NO_SEED", ()))
        assert first <= set(merged["HOOKS"]), f"HOOKS_FIRST names unknown prefixes: {first - set(merged['HOOKS'])}"
        assert bare <= first, f"NO_SEED prefixes must also be HOOKS_FIRST: {bare - first}"
        merged["FIRST"], merged["NO_SEED"] = first, bare
        _MAPS = merged
    return _MAPS


def hooks():
    return _maps()["HOOKS"]


def _longest(table, path):
    matches = [prefix for prefix in table if path.startswith(prefix)]
    return max(matches, key=len) if matches else None


def _build(prefix, operation, world):
    _ACTIVE.append(prefix)
    try:
        return hooks()[prefix](world, operation, world.actor)
    finally:
        _ACTIVE.pop()


def run_first(operation, world):
    """Run the matching builder now if its prefix is in HOOKS_FIRST; True when it ran (so ``run`` must not repeat it)."""
    prefix = _longest(hooks(), operation.path)
    if _ACTIVE or prefix is None or prefix not in _maps()["FIRST"]:
        return False
    _build(prefix, operation, world)
    return True


def no_seed(operation):
    """True when the matching builder is HOOKS_FIRST and its prefix declares NO_SEED."""
    prefix = _longest(hooks(), operation.path)
    return not _ACTIVE and prefix is not None and prefix in _maps()["NO_SEED"]


def run(operation, world):
    """Run the builder of the longest route-template prefix of operation.path, if any (after the default seed)."""
    prefix = _longest(hooks(), operation.path)
    if _ACTIVE or prefix is None:
        return None
    return _build(prefix, operation, world)


def values_override(operation, serializer, world, bindings):
    """Body facts a family supplies for this route (longest VALUES prefix), or {} when none match."""
    table = _maps()["VALUES"]
    prefix = _longest(table, operation.path)
    if prefix is None:
        return {}
    entry = table[prefix]
    return dict(entry(world, operation, serializer, bindings) if callable(entry) else entry)


def version_override(operation, world):
    """A lane builder may publish ``world.objects['d02_expected_version']``: a callable returning the version of the
    aggregate the route really compares (read at request time, so setup writers that bump it never leave it stale)."""
    supplier = world.objects.get("d02_expected_version")
    return supplier() if callable(supplier) else None
