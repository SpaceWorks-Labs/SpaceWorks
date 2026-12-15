"""Complete the required peers of nested list/dict entries before a boundary is overlaid (D01 round 5).

The valid adapter body only carries REQUIRED top-level keys. A boundary path such as
``kit_components.0.key`` therefore overlaid ``[{"key": ...}]`` onto a body with no ``kit_components`` at all, and the
child serializer refused the entry for its other required fields ("label"/"quantity" required) - the probe never
reached the field under test. Here every missing ancestor on the way to the target is first filled with the shared
D07 sampler's complete body for that child (``payload``), exactly as the real client would send it; the target is
then overlaid by the caller. Existing values of the adapter body are never changed, and a sampler refusal leaves the
body untouched (the original, strictly weaker, probe then runs and reports its own fixture gap).
"""
from copy import deepcopy

from rest_framework import serializers as s

MISSING = object()


def child_of(node, part):
    if isinstance(node, s.ListSerializer):
        return node.child
    if isinstance(node, s.ListField):
        return node.child
    if isinstance(node, s.DictField):
        return node.child
    if isinstance(node, s.ManyRelatedField):
        return node.child_relation
    return node.fields[part]


def fetch(holder, part):
    if isinstance(holder, list):
        return holder[part] if isinstance(part, int) and part < len(holder) else MISSING
    if isinstance(holder, dict):
        return holder.get(part, MISSING)
    return MISSING


def empty_container(node):
    if isinstance(node, (s.ListSerializer, s.ListField, s.ManyRelatedField)):
        return []
    return {}


def store(holder, part, value):
    if isinstance(holder, list):
        while len(holder) <= part:
            holder.append(None)
    holder[part] = value


def complete_peers(root, path, body, world):
    """``body`` with every missing ancestor of ``path`` (all but the target) sampled complete."""
    if world is None or len(path) < 2:
        return body
    from tests.census.adapters.d07_inputs import payload
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    result = deepcopy(body) if isinstance(body, (dict, list)) else {}
    node, holder = root, result
    try:
        for part in path[:-1]:
            child = child_of(node, part)
            value = fetch(holder, part)
            if isinstance(child, s.Serializer) and isinstance(value, dict):
                from tests.census.adapters.d01_serializer_seeds import serializer_seed

                seed = serializer_seed(child)
                if seed is not None:
                    value = {**seed, **value}
                    store(holder, part, value)
            elif value is MISSING or value is None or not isinstance(value, (dict, list)):
                if isinstance(child, s.Serializer):
                    from tests.census.adapters.d01_serializer_seeds import serializer_seed
                    value = serializer_seed(child) or payload(child, world)
                elif isinstance(child, s.ListSerializer):
                    value = []
                else:
                    value = empty_container(child)
                    if isinstance(child, s.ListField) and (child.min_length or 0) > 1:
                        # A nested list with a minimum length (a [country, method] pair) must be complete before one slot is replaced.
                        from tests.census.boundaries_census_D01 import seed as field_seed
                        value = [field_seed(child.child, world) for _ in range(child.min_length)]
                store(holder, part, value)
            node, holder = child, value
    except (UnsupportedAdapter, KeyError, AssertionError, s.ValidationError):
        return body
    return result
