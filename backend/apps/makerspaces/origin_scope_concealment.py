"""Decision 625: a native staff refusal never reveals whether an object id exists in another tenant.

A route is OBJECT-ADDRESSED when its tenant is resolved by looking an object (or event) up from an id in the
path. For those routes a foreign object and a missing object must answer byte-identically; the
"does not match" wording is kept for a mismatch the caller can already see in its own request (the
selected makerspace vs a makerspace id in the path, a query parameter or the body).
"""

from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied


def _names_the_tenant(key):
    # Only a makerspace_* kwarg names the tenant. Every `slug` on a native staff route belongs to an object (the website
    # session delay's `slug`, the card-design font's `family_slug`), so it must not make a foreign id look like a visible
    # mismatch (decisions 733/1204/1543).
    return "makerspace" in key


def is_object_addressed(request):
    """True when the path carries object ids only, so the tenant came from a lookup, not from the request."""
    kwargs = getattr(getattr(request, "resolver_match", None), "kwargs", None) or {}
    if not kwargs:
        return False
    return not any(_names_the_tenant(key) for key in kwargs)


def uniform_object_refusal():
    """The one refusal for a foreign or missing object id on a native staff route."""
    return PermissionDenied(gettext("A staff role in this makerspace is required."))
