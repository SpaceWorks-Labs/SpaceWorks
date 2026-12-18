"""Extension seam for smart-group conditions owned by OTHER core apps (additive; the built-in leaves are untouched).

An app registers one `Predicate` per leaf field from its `AppConfig.ready()`:

* `ops`      -- the operators the leaf accepts;
* `validate(node, space) -> dict`   -- the extra keys of the normalised leaf (`field` and `op` are added here);
                                       raise `SmartGroupError` for a malformed or cross-tenant node;
* `matches(leaf, membership, now) -> bool`   -- the pure evaluator for one member;
* `compile(leaf, space, base, now, cache) -> Q`  -- the same condition over the already narrowed `base` queryset
                                       (`cache` is shared by every leaf of one compile).

A registered leaf counts toward `MAX_PYTHON_LEAVES` (it may decrypt answers). The two paths must agree; the owning app
tests that.
"""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Predicate:
    ops: tuple
    validate: Callable
    matches: Callable
    compile: Callable


PREDICATES: dict[str, Predicate] = {}


def register(field, predicate):
    PREDICATES[field] = predicate
