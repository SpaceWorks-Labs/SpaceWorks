"""Parse a query-string id as a positive bigint, or refuse it without a 500.

``str.isdigit()`` is true for Unicode digits such as "\u00b2" that ``int()`` rejects with ``ValueError`` (HTTP 500),
and for numbers wider than the database column. Only ASCII digits in the bigint range count as an id.
"""

MAX_BIGINT = 2**63 - 1
_BIGINT_DIGITS = len(str(MAX_BIGINT))


def ascii_int(raw):
    """The positive integer in ``raw`` (ASCII digits only, at most a bigint), else None."""
    text = str(raw if raw is not None else "").strip()
    if not (text.isascii() and text.isdigit()):
        return None
    text = text.lstrip("0")
    if not text or len(text) > _BIGINT_DIGITS:
        return None
    value = int(text)
    return value if 0 < value <= MAX_BIGINT else None
