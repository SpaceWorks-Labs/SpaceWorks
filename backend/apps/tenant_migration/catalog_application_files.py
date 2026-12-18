"""Decisions 989/990: tenant-dump field snapshot, authority and uniqueness for application-form files.

An attached file travels with the retained application it belongs to (`admission.export_row_policy`, the closure in
`tenant_dump_source_projection`), as bytes under its own object key like a card photo. A transient row (not yet
attached, or being deleted) and a file owned by a stub-linked person never travel (`tenant_dump_user_rows`). The
request reference is remapped with the application; the owner is a user edge.
"""
from apps.data_export.classification_domain import EXPORTED_MODEL_FIELDS as _DOMAIN

_LABEL = "makerspaces.MembershipApplicationFile"
FIELD_NAMES = {_LABEL: frozenset(_DOMAIN[_LABEL].split())}
PROJECTED_LABELS = frozenset(FIELD_NAMES)


def authority_entries(authority, disposition):
    keep = disposition.PRESERVE
    names = ("question_id purpose state generation expected_bytes actual_bytes declared_mime canonical_mime sha256 "
             "object_key scan_status created_at expires_at ready_at attached_at")
    return tuple(((_LABEL, name), authority(keep, "An attached application file is part of the retained application "
                                                  "history; its bytes travel under their own key."))
                 for name in names.split())


def unique_rules(preserve, policy, generator):
    return {(_LABEL, "field:object_key"): policy(
        preserve, "Keep the archived private file key unless it collides on the target.",
        field="object_key", generator=generator)}
