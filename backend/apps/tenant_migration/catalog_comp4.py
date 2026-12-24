"""Decision 980 (COMP-4): tenant-dump field snapshot, authority and uniqueness.

Everything travels with the space (data_export `classification_comp4`); foreign keys remap like any other. Notices,
pauses and lost-and-found items are the space's own records and are preserved as written; the target's own switches
decide whether any of it is shown or enforced (a preserved pause is resumed by the target's sweep on the resume day,
or by its staff).
"""
# Kept literal (not imported from data_export): the dump snapshot is a pinned, independent record.
_FIELDS = {
    "notifications.SpaceNotice": ("id makerspace unit title body link_url link_label pinned image_asset image_alt audience starts_at ends_at "
                                  "created_by updated_by removed_by removed_at announced_at created_at updated_at"),
    "notifications.SpaceNoticeDismissal": "id notice makerspace user dismissed_at",
    "makerspaces.MembershipFreeze": ("id makerspace membership term status starts_at resume_at resumed_at "
                                     "shifted_seconds reason requested_by_member created_by resumed_by created_at"),
    "makerspaces.LostFoundItem": ("id makerspace description details found_on found_location status "
                                  "claim_requested_by claim_requested_at claim_note claimed_by claimed_by_name "
                                  "claimed_at disposed_at disposal_note logged_by resolved_by created_at updated_at"),
}
PROJECTED_LABELS = frozenset(_FIELDS)
FIELD_NAMES = {label: frozenset(names.split()) for label, names in _FIELDS.items()}

_PRESERVED = {
    "notifications.SpaceNotice": ("title body link_url link_label pinned image_alt audience starts_at ends_at removed_at "
                                  "announced_at created_at updated_at"),
    "notifications.SpaceNoticeDismissal": "dismissed_at",
    "makerspaces.MembershipFreeze": ("status starts_at resume_at resumed_at shifted_seconds reason "
                                     "requested_by_member created_at"),
    "makerspaces.LostFoundItem": ("description details found_on found_location status claim_requested_at claim_note "
                                  "claimed_by_name claimed_at disposed_at disposal_note created_at updated_at"),
}


def authority_entries(authority, disposition):
    keep = disposition.PRESERVE
    return tuple(
        ((label, name), authority(keep, "The space's own notice, pause or lost-and-found record; the target's "
                                        "switches decide whether it is shown or enforced."))
        for label, names in _PRESERVED.items() for name in names.split())

