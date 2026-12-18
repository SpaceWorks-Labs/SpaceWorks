"""Decisions 978-982: tenant-dump field snapshot and authority for `ShowcaseHide` (data_export `classification_showcase`)."""
from apps.data_export.classification_showcase import FIELDS as _FIELDS

FIELD_NAMES = {label: frozenset(names.split()) for label, names in _FIELDS.items()}
PROJECTED_LABELS = frozenset(FIELD_NAMES)


def authority_entries(authority, disposition):
    keep = disposition.PRESERVE
    return tuple((("makerspaces.ShowcaseHide", name), authority(keep, "A staff moderation mark; it sends nothing."))
                 for name in "kind skill_key project_id reason".split())
