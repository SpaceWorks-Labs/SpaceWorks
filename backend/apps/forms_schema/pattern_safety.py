"""Static safety check for staff-written form regexes (SECURITY-REVIEW-JOIN F-1).

A form pattern runs server-side on member input, so catastrophic backtracking must be impossible, not just unlikely.
The allowed subset is decided on the parsed pattern (Python's own regex parser), not on its text:

* no backreferences, lookarounds or conditionals;
* a repeat that can match more than once (`+`, `*`, `{2,}`) may not contain another such repeat or an alternation,
  directly or through nested groups - this catches `(a+)+`, `(a|aa)+`, `(a|a?)+`, `(x|xx|xxx)+y` and friends.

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


def _unsafe(items, repeating):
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
        if any(_unsafe(child, inside) for child in _children(op, av)):
            return True
    return False


def is_safe_pattern(pattern):
    """True when the pattern parses and stays inside the linear-time-friendly subset."""
    try:
        parsed = _p.parse(pattern)
    except (_c.error, RecursionError, OverflowError):
        return False
    return not _unsafe(parsed, False)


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
