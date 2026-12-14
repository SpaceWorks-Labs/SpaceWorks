"""Static safety check for staff-written form regexes (SECURITY-REVIEW-JOIN F-1).

A form pattern runs server-side on member input, so catastrophic backtracking must be impossible, not just unlikely.
The allowed subset is decided on the parsed pattern (Python's own regex parser), not on its text:

* no backreferences, lookarounds or conditionals;
* a repeat that can match more than once (`+`, `*`, `{2,}`) may not contain another such repeat or an alternation,
  directly or through nested groups;
* adjacent unbounded repeats must consume disjoint characters, including across optional separators.

Plain character classes, optional groups and a single level of quantifiers stay legal. Evaluation additionally caps
the input length and uses the `regex` module's match timeout when it is installed.
"""
try:  # Python 3.11+
    from re import _constants as _c, _parser as _p
except ImportError:  # pragma: no cover
    import sre_constants as _c, sre_parse as _p

MAX_INPUT = 2000
_REPEATS = tuple(getattr(_c, name) for name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT") if hasattr(_c, name))
_BANNED = tuple(getattr(_c, name) for name in ("GROUPREF", "GROUPREF_EXISTS", "GROUPREF_IGNORE", "ASSERT", "ASSERT_NOT")
                if hasattr(_c, name))


def _children(op, av):
    if op == _c.SUBPATTERN:
        return [av[-1]]
    if op == _c.BRANCH:
        return list(av[1])
    if op in _REPEATS:
        return [av[2]]
    if hasattr(_c, "ATOMIC_GROUP") and op == _c.ATOMIC_GROUP:
        return [av]
    return []


def _character_atoms(items):
    if len(items) != 1:
        return None
    op, av = items[0]
    if op == _c.SUBPATTERN:
        return None if av[1] or av[2] else _character_atoms(av[-1])
    atoms = av if op == _c.IN else [(op, av)]
    ranges = []
    for kind, value in atoms:
        if kind == _c.LITERAL:
            ranges.append((value, value))
        elif kind == _c.RANGE:
            ranges.append(value)
        elif kind == _c.CATEGORY and value in (_c.CATEGORY_DIGIT, _c.CATEGORY_SPACE, _c.CATEGORY_WORD):
            ranges.append(value)
        else:
            return None
    return ranges


def _overlap(left, right):
    if isinstance(left, tuple) and isinstance(right, tuple):
        return left[0] <= right[1] and right[0] <= left[1]
    if isinstance(left, tuple) or isinstance(right, tuple):
        interval, category = (left, right) if isinstance(left, tuple) else (right, left)
        if interval[1] > 127:
            return True
        for point in range(interval[0], interval[1] + 1):
            char = chr(point)
            if (category == _c.CATEGORY_DIGIT and char.isdecimal()
                    or category == _c.CATEGORY_SPACE and char.isspace()
                    or category == _c.CATEGORY_WORD and (char.isalnum() or char == "_")):
                return True
        return False
    return left == right or {left, right} == {_c.CATEGORY_DIGIT, _c.CATEGORY_WORD}


def _flat_sequence(items):
    for op, av in items:
        if op == _c.SUBPATTERN and not (av[1] or av[2]):
            yield from _flat_sequence(av[-1])
        else:
            yield op, av


def _sequential(items, *, ignore_case):
    previous = []
    for op, av in _flat_sequence(items):
        if op in _REPEATS and av[1] == _c.MAXREPEAT:
            current = None if ignore_case else _character_atoms(av[2])
            if any(current is None or earlier is None or any(
                _overlap(left, right) for left in current for right in earlier
            ) for earlier in previous):
                return True
            if av[0]:
                previous.clear()
            previous.append(current)
        elif _p.SubPattern(items.state, [(op, av)]).getwidth()[0] > 0:
            previous.clear()
    return False


def _unsafe(items, repeating, ignore_case):
    if _sequential(items, ignore_case=ignore_case):
        return True
    for op, av in items:
        if op in _BANNED:
            return True
        if op == _c.BRANCH and repeating:
            return True
        inside = repeating
        if op in _REPEATS and av[1] > 1:
            if repeating:
                return True
            inside = True
        child_ignore_case = ignore_case
        if op == _c.SUBPATTERN:
            child_ignore_case = bool((ignore_case or av[1] & _c.SRE_FLAG_IGNORECASE)
                                     and not av[2] & _c.SRE_FLAG_IGNORECASE)
        if any(_unsafe(child, inside, child_ignore_case) for child in _children(op, av)):
            return True
    return False


def is_safe_pattern(pattern):
    """True when the pattern parses and stays inside the linear-time-friendly subset."""
    try:
        parsed = _p.parse(pattern)
    except (_c.error, RecursionError, OverflowError):
        return False
    return not _unsafe(parsed, False, bool(parsed.state.flags & _c.SRE_FLAG_IGNORECASE))


def safe_fullmatch(pattern, value):
    """Whole-value match with a hard input cap and, where available, a per-match timeout. Returns a bool."""
    if len(value) > MAX_INPUT:
        return False
    try:
        import regex
    except ImportError:
        import re
        return re.fullmatch(pattern, value) is not None
    try:
        return regex.fullmatch(pattern, value, timeout=1.0) is not None
    except TimeoutError:
        return False
