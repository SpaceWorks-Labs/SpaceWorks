"""Public numbers and places of a moved page are off until staff of the new server turn them on again."""

from copy import deepcopy

_DOCUMENTS = {
    ("makerspaces.MakerspacePublicPageRevision", "document"): lambda value: value,
    ("events.EventPage", "editorial_document"): lambda value: value,
    ("events.EventPageRevision", "document"): lambda value: value.get("editorial_document") or {},
}


def close_disclosure(section):
    if section["type"] == "stats":
        section["payload"]["publish_public_member_count"] = False
    elif section["type"] == "location":
        section["payload"]["enabled_publicly"] = False


def without_disclosures(label, name, value):
    """The same rule for a raw dump row, which keeps its keys and needs no other rewriting."""
    editorial = _DOCUMENTS.get((label, name))
    if editorial is None or not isinstance(value, dict):
        return value
    value = deepcopy(value)
    for section in editorial(value).get("sections") or ():
        close_disclosure(section)
    return value
