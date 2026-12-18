"""Bounded fair finite choices and declared optional peer groups (D09 only)."""
from heapq import heappop, heappush
from itertools import combinations

from tests.census.adapters.d09_documents import LIMIT


def finite_product(parts):
    """A wide last choice cannot consume all attempts before the first changes."""
    if any(not part for part in parts):
        return
    start = (0,) * len(parts)
    pending, seen = [(0, start)], {start}
    for _attempt in range(LIMIT):
        if not pending:
            return
        _cost, indices = heappop(pending)
        yield tuple(part[index] for part, index in zip(parts, indices))
        for position, part in enumerate(parts):
            if indices[position] + 1 >= len(part):
                continue
            following = (*indices[:position], indices[position] + 1, *indices[position + 1:])
            if following not in seen:
                seen.add(following)
                heappush(pending, (sum(following), following))


def peer_groups(names):
    groups = [iter(combinations(names, size)) for size in range(1, min(3, len(names)) + 1)]
    while groups:
        active = []
        for group in groups:
            value = next(group, None)
            if value is not None:
                yield value
                active.append(group)
        groups = active


def peer_attempts(choices):
    """Interleave peer groups AND their values within one global attempt budget."""
    from collections import deque
    groups = iter(peer_groups(tuple(choices)))
    active = deque()
    for _attempt in range(LIMIT):
        names = next(groups, None)
        if names is not None:
            active.append((names, iter(finite_product([choices[name] for name in names]))))
        # Each turn offers the newly introduced group before returning to a
        # wide earlier field; neither a group's values nor its size monopolize.
        if names is not None:
            active.rotate(1)
        while active:
            group, values = active.popleft()
            value = next(values, None)
            if value is not None:
                active.append((group, values))
                yield group, value
                break
        else:
            return
