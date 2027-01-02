"""Mandatory field policy shared by readiness and fenced key maintenance."""

from .crypto import PiiKeyReferenced
from .registry import all_fields


def mandatory_fields():
    return tuple(item for item in all_fields() if item.encryption_required)


def assert_key_unreferenced(makerspace_id, version):
    """Refuse to retire a key any stored value or history still needs, and say which."""
    from .key_references import reference_to

    needed_by = reference_to(makerspace_id, version)
    if needed_by is not None:
        raise PiiKeyReferenced(needed_by)
