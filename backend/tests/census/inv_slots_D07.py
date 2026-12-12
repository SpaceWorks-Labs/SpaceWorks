"""Eligibility of path slots for the generated foreign-object probe (obligation 1, programme D07-INVENTORY).

A slot is eligible when the code itself says what it selects: a tenant selector (`makerspace_id`/`makerspace_pk`/
`makerspace_slug`/`space_slug`), or exactly ONE model reached by an explicit ORM `pk=`/`id=` lookup of the selector
(`d07_source.selector_models`). A slot whose model is ambiguous, absent or a finite vocabulary stays OPEN for a lane:
a fake foreign object would be a guess, not evidence.
"""
from functools import lru_cache

from tests.census.inventory_census_D07 import PARAM, operations, staff

TENANT_ID = frozenset({"makerspace_id", "makerspace_pk"})
TENANT_SLUG = frozenset({"makerspace_slug", "space_slug"})


@lru_cache(maxsize=1)
def base_covered():
    """Slots the existing guards already credit (registry objects, base generated slots, staff path tenants)."""
    from tests.census.test_generated_objects_census_D07 import generated_cases
    from tests.census.test_objects_census_D07 import OBJECT_HTTP_CASES
    covered = {(op.key, "pk" if "<int:pk>" in op.path else "product_pk") for op in operations() if op.key in OBJECT_HTTP_CASES}
    covered |= {(op.key, selector) for op, _conv, selector, _model, _primary in generated_cases()}
    covered |= {(op.key, name) for op in operations() if staff(op)
                for _conv, name in PARAM.findall(op.path) if name in TENANT_ID}
    return frozenset(covered)


def resolve(op, converter, selector):
    """('tenant', None) | ('model', Model) | None when the slot needs a lane's judgement."""
    from tests.census.adapters.d07_source import selector_models
    if selector in TENANT_ID and converter == "int":
        return "tenant", None
    if selector in TENANT_SLUG and converter == "slug":
        return "tenant", None
    if converter not in {"int", "uuid"} or getattr(op.callback, "cls", None) is None:
        return None
    try:
        handler = getattr(op.cls, getattr(op.callback, "actions", {}).get(op.method.lower(), op.method.lower()))
        models = selector_models(handler, selector, op.cls)
    except Exception:  # an uninspectable handler is an open slot, never a guess
        return None
    return ("model", next(iter(models))) if len(models) == 1 else None


@lru_cache(maxsize=1)
def eligible():
    covered, found = base_covered(), []
    for op in operations():
        for converter, selector in PARAM.findall(op.path):
            if (op.key, selector) in covered:
                continue
            resolved = resolve(op, converter, selector)
            if resolved is not None:
                found.append((op, converter, selector, resolved[1], resolved[0]))
    return tuple(found)
