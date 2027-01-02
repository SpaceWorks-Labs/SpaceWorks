"""Storage limits shared by DRF and the adapter's JSON Schema validators."""

JSON_TEXT_LIMIT = 1_000_000  # The adapter schema's existing default for an unbounded string.


def storable_text(value, max_length=JSON_TEXT_LIMIT):
    """Return the error code for text PostgreSQL cannot store or the field cannot hold."""
    if "\x00" in value:
        return "null_characters_not_allowed"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "surrogate_characters_not_allowed"
    if len(value) > max_length:
        return "max_length"
    return None


def decimal_query_value(value):
    """Parse a decimal query parameter, leaving absent and malformed values unset."""
    raw = str(value) if value is not None else ""
    if not raw.isdecimal():
        return None
    try:
        return int(raw)
    except ValueError:  # Python limits the number of digits in an integer string.
        return None


def json_strings(value):
    """Walk JSON values and flag unsafe object keys without putting them in field paths."""
    pending = [((), value)]
    while pending:
        path, item = pending.pop()
        if isinstance(item, str):
            yield path, item
        elif isinstance(item, dict):
            for key, child in reversed(item.items()):
                if isinstance(key, str) and storable_text(key):
                    yield (*path, None), key
                else:
                    pending.append(((*path, key), child))
        elif isinstance(item, (list, tuple)):
            pending.extend(((*path, index), child) for index, child in reversed(list(enumerate(item))))
