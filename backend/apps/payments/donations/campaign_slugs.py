"""A campaign's link name is made by the server (persona-fx-shop-funds F11).

ASCII, so the link can be typed and shared anywhere; a name with no Latin letters or digits
becomes `campaign-<n>`. A name used before gets a number.
"""

from django.utils.text import slugify

LENGTH = 80


def free_slug(name, taken):
    """`taken`: callable(slug) -> True when this space already uses it."""
    base = slugify(name)[:LENGTH].strip("-")
    number = 1
    candidate = base
    if not base:
        base, candidate = "campaign", "campaign-1"
    while taken(candidate):
        number += 1
        suffix = f"-{number}"
        candidate = f"{base[:LENGTH - len(suffix)]}{suffix}"
    return candidate
